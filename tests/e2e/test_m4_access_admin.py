"""M4 E2E: admin authorization/audit, canAccess matrix with entitlements,
multi-entitlement best selection (no stacking), real-time expiry, unrestricted
pass must not leak unreleased models, series subscribe & account isolation.

Live backend 127.0.0.1:8000 + shared MySQL 5.7/Redis. Admin credentials come
from root .env BOOTSTRAP_ADMIN_* or MUSE_E2E_ADMIN_* (never printed).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import pytest

from conftest import (
    E2eUser,
    create_profile,
    db_cursor,
    register_user,
    require_session_created_or_skip,
)


@pytest.fixture(scope="module")
def user_g(http):
    return register_user(http, "m4g")


def _create_batch(http, admin: E2eUser, **overrides) -> dict:
    payload = {
        "batch_name": f"pr-m4-{uuid.uuid4().hex[:10]}",
        "ticket_type": "swell_pass",
        "scope_type": "restricted",
        "allowed_targets": ["series:muse"],
        "quantity": 1,
    }
    payload.update(overrides)
    response = http.post("/admin/passes", headers=admin.headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _redeem(http, user: E2eUser, plain: str, key: str | None = None) -> dict:
    response = http.post(
        "/passes/redeem",
        headers={**user.headers, "Idempotency-Key": key or str(uuid.uuid4())},
        json={"pass_plain": plain},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _admin_model(http, admin: E2eUser, model_key: str) -> dict:
    listed = http.get("/admin/models", headers=admin.headers)
    assert listed.status_code == 200, listed.text
    for item in listed.json()["data"]["items"]:
        if item["model_key"] == model_key:
            return item
    raise AssertionError(f"model {model_key} not found in admin list")


def test_admin_auth_and_model_management_audit(http, admin_user: E2eUser, user_b: E2eUser) -> None:
    # Unauthenticated -> 401.
    for path in ("/admin/models", "/admin/passes", "/admin/passes/batches"):
        resp = http.get(path)
        assert resp.status_code == 401, (path, resp.text)

    model_id = _admin_model(http, admin_user, "mirror-rivus")["id"]
    normal_user_calls = [
        ("GET", "/admin/models", None),
        ("GET", f"/admin/models/{model_id}", None),
        ("PATCH", f"/admin/models/{model_id}", {"is_download_allowed": True}),
        ("GET", "/admin/passes", None),
        ("POST", "/admin/passes", {"batch_name": "x", "ticket_type": "swell_pass", "scope_type": "restricted", "allowed_targets": ["series:muse"], "quantity": 1}),
        ("GET", "/admin/passes/batches", None),
    ]
    for method, path, body in normal_user_calls:
        resp = http.request(method, path, headers=user_b.headers, json=body)
        assert resp.status_code == 403, (method, path, resp.text)
        assert resp.json()["code"] == "AUTH_FORBIDDEN"

    # Admin list/detail include AI labels and admin fields.
    listed = http.get("/admin/models", headers=admin_user.headers)
    assert listed.status_code == 200
    items = listed.json()["data"]["items"]
    assert len(items) >= 5
    for item in items:
        assert item["is_ai_generated"] is True
        assert item["non_commercial_notice"]
        assert {"engine_config", "request_timeout_ms", "created_at", "updated_at"} <= set(item)
    detail = http.get(f"/admin/models/{model_id}", headers=admin_user.headers)
    assert detail.status_code == 200
    original = detail.json()["data"]

    # reason-only patch -> 400; invalid enum -> 422; unknown model -> 404.
    reason_only = http.patch(
        f"/admin/models/{model_id}",
        headers=admin_user.headers,
        json={"reason": "only a reason, no change"},
    )
    assert reason_only.status_code == 400
    assert reason_only.json()["code"] == "VALIDATION_ERROR"
    invalid_enum = http.patch(
        f"/admin/models/{model_id}",
        headers=admin_user.headers,
        json={"status": "bogus"},
    )
    assert invalid_enum.status_code == 422
    unknown = http.patch(
        f"/admin/models/{uuid.uuid4()}",
        headers=admin_user.headers,
        json={"status": "released"},
    )
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "MODEL_NOT_FOUND"

    toggle_reason = f"e2e-toggle-{uuid.uuid4().hex[:12]}"
    try:
        patched = http.patch(
            f"/admin/models/{model_id}",
            headers=admin_user.headers,
            json={"is_download_allowed": True, "reason": toggle_reason},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["data"]["is_download_allowed"] is True

        # Public portal reflects the change (and AI labels remain).
        public = http.get("/models")
        public_item = next(m for m in public.json()["data"]["items"] if m["id"] == model_id)
        assert public_item["is_download_allowed"] is True

        with db_cursor() as cur:
            cur.execute(
                "SELECT * FROM audit_logs WHERE target_id=%s AND reason=%s ORDER BY created_at DESC LIMIT 1",
                (model_id, toggle_reason),
            )
            audit = cur.fetchone()
        assert audit is not None, "admin model change must write audit_logs"
        assert audit["action"] == "model.update"
        assert audit["target_type"] == "model_version"
        assert audit["admin_user_id"] == admin_user.id
        before_json = audit["before_json"]
        after_json = audit["after_json"]
        if isinstance(before_json, str):
            before_json = json.loads(before_json)
        if isinstance(after_json, str):
            after_json = json.loads(after_json)
        assert before_json["is_download_allowed"] is False
        assert after_json["is_download_allowed"] is True
        assert "password" not in str(before_json).lower()

        # No-op patch (same value) must not write an audit row.
        noop_reason = f"e2e-noop-{uuid.uuid4().hex[:12]}"
        noop = http.patch(
            f"/admin/models/{model_id}",
            headers=admin_user.headers,
            json={"is_download_allowed": True, "reason": noop_reason},
        )
        assert noop.status_code == 200
        with db_cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM audit_logs WHERE reason=%s", (noop_reason,))
            assert cur.fetchone()["n"] == 0
    finally:
        restore = http.patch(
            f"/admin/models/{model_id}",
            headers=admin_user.headers,
            json={
                "is_download_allowed": original["is_download_allowed"],
                "reason": f"e2e-restore-{uuid.uuid4().hex[:12]}",
            },
        )
        assert restore.status_code == 200, restore.text


def test_session_access_matrix_multi_entitlement_and_expiry(
    http, admin_user: E2eUser, user_a: E2eUser, m4_verified_profile: dict
) -> None:
    profile_id = m4_verified_profile["profile"]["id"]
    muse = _admin_model(http, admin_user, "muse-rivus")
    original_access_type = muse["access_type"]
    today = datetime.now(timezone.utc).date()
    prior_usage = None
    with db_cursor() as cur:
        cur.execute(
            "SELECT turns_used FROM quota_usage_daily WHERE user_id=%s AND usage_date=%s",
            (user_a.id, today),
        )
        row = cur.fetchone()
        prior_usage = row["turns_used"] if row else None

    created_pass_ids: list[str] = []
    try:
        # Switch muse-rivus to pass_required.
        switch = http.patch(
            f"/admin/models/{muse['id']}",
            headers=admin_user.headers,
            json={"access_type": "pass_required", "reason": f"e2e-access-{uuid.uuid4().hex[:8]}"},
        )
        assert switch.status_code == 200, switch.text
        assert switch.json()["data"]["access_type"] == "pass_required"

        def session_call():
            return http.post(
                "/sessions",
                headers=user_a.headers,
                json={
                    "persona_profile_id": profile_id,
                    "interaction_mode": "voice_direct",
                    "delivery_type": "turn_mp4",
                    "locale": "zh-CN",
                },
            )

        # No covering entitlement -> 403 PASS_REQUIRED.
        denied = session_call()
        assert denied.status_code == 403, denied.text
        assert denied.json()["code"] == "PASS_REQUIRED"

        # Two independent entitlements covering the model: low (20/day) and high (50/day).
        low_batch = _create_batch(
            http,
            admin_user,
            ticket_type="swell_pass",
            scope_type="restricted",
            allowed_targets=["series:muse"],
            duration_hours=72,
            quota_config={"daily_turns": 20, "daily_video_seconds": 120, "max_concurrency": 1},
            quantity=1,
        )
        high_batch = _create_batch(
            http,
            admin_user,
            ticket_type="swell_pass",
            scope_type="restricted",
            allowed_targets=["model:muse-rivus"],
            duration_hours=24,
            quota_config={"daily_turns": 50, "daily_video_seconds": 300, "max_concurrency": 1},
            quantity=1,
        )
        ent_low = _redeem(http, user_a, low_batch["passes"][0]["pass_plain"])
        ent_high = _redeem(http, user_a, high_batch["passes"][0]["pass_plain"])
        created_pass_ids = [ent_low["entitlement"]["id"], ent_high["entitlement"]["id"]]

        # Seed today's usage at 20 turns: only the highest quota (50) allows a session.
        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO quota_usage_daily
                    (id, user_id, guest_session_id, subject_ip, usage_date, turns_used,
                     video_seconds_used, created_at, updated_at)
                VALUES (%s, %s, NULL, NULL, %s, 20, 0, UTC_TIMESTAMP(6), UTC_TIMESTAMP(6))
                ON DUPLICATE KEY UPDATE turns_used=20, video_seconds_used=0
                """,
                (str(uuid.uuid4()), user_a.id, today),
            )

        allowed = session_call()
        require_session_created_or_skip(allowed)
        assert allowed.status_code == 201, (
            "highest daily_turns (50) must be selected without stacking; "
            f"used=20 should allow the session. got {allowed.status_code}: {allowed.text}"
        )

        # Account summary shows both independent cards.
        summary = http.get("/account/summary", headers=user_a.headers).json()["data"]
        card_ids = {card["id"] for card in summary["entitlements"]}
        assert set(created_pass_ids) <= card_ids

        # Real-time expiry: expire both entitlements -> 403 ENTITLEMENT_EXPIRED immediately.
        with db_cursor() as cur:
            for ent_id in created_pass_ids:
                cur.execute(
                    "UPDATE entitlements SET expires_at = UTC_TIMESTAMP(6) - INTERVAL 1 HOUR WHERE id=%s",
                    (ent_id,),
                )
        expired = session_call()
        assert expired.status_code == 403, expired.text
        assert expired.json()["code"] == "ENTITLEMENT_EXPIRED"

        # Summary computes expired status in real time.
        summary_after = http.get("/account/summary", headers=user_a.headers).json()["data"]
        statuses = {card["id"]: card["status"] for card in summary_after["entitlements"]}
        for ent_id in created_pass_ids:
            assert statuses[ent_id] == "expired"
    finally:
        restore = http.patch(
            f"/admin/models/{muse['id']}",
            headers=admin_user.headers,
            json={"access_type": original_access_type, "reason": f"e2e-restore-{uuid.uuid4().hex[:8]}"},
        )
        assert restore.status_code == 200, restore.text
        with db_cursor() as cur:
            if prior_usage is None:
                cur.execute(
                    "DELETE FROM quota_usage_daily WHERE user_id=%s AND usage_date=%s",
                    (user_a.id, today),
                )
            else:
                cur.execute(
                    "UPDATE quota_usage_daily SET turns_used=%s WHERE user_id=%s AND usage_date=%s",
                    (prior_usage, user_a.id, today),
                )


def test_unrestricted_pass_does_not_reveal_unreleased_models(
    http, admin_user: E2eUser, user_g: E2eUser
) -> None:
    mirror = _admin_model(http, admin_user, "mirror-rivus")
    original_status = mirror["status"]
    try:
        hide = http.patch(
            f"/admin/models/{mirror['id']}",
            headers=admin_user.headers,
            json={"status": "draft", "reason": f"e2e-draft-{uuid.uuid4().hex[:8]}"},
        )
        assert hide.status_code == 200, hide.text

        unrestricted = _create_batch(
            http,
            admin_user,
            ticket_type="tide_pass",
            scope_type="unrestricted",
            allowed_targets=[],
            duration_hours=24,
            quantity=1,
        )
        plain = unrestricted["passes"][0]["pass_plain"]
        _redeem(http, user_g, plain)

        models = http.get("/models", headers=user_g.headers)
        assert models.status_code == 200
        keys = {m["model_key"] for m in models.json()["data"]["items"]}
        assert "mirror-rivus" not in keys, "draft model must stay hidden from portal even with unrestricted pass"

        # Preview lists only portal-visible applicable models and never leaks the draft model.
        second = _create_batch(
            http,
            admin_user,
            ticket_type="tide_pass",
            scope_type="unrestricted",
            allowed_targets=[],
            duration_hours=24,
            quantity=1,
        )
        preview = http.post(
            "/passes/preview", headers=user_g.headers, json={"pass_plain": second["passes"][0]["pass_plain"]}
        )
        assert preview.status_code == 200, preview.text
        data = preview.json()["data"]
        assert data["allowed_targets"] == []
        preview_keys = {m.get("model_key") for m in data["applicable_models"]}
        assert "mirror-rivus" not in preview_keys
        assert "mirror-rivus" not in preview.text
    finally:
        restore = http.patch(
            f"/admin/models/{mirror['id']}",
            headers=admin_user.headers,
            json={"status": original_status, "reason": f"e2e-restore-{uuid.uuid4().hex[:8]}"},
        )
        assert restore.status_code == 200, restore.text


def test_series_subscribe_and_account_isolation(http, user_a: E2eUser, user_b: E2eUser) -> None:
    email = f"pr-sub-{uuid.uuid4().hex[:10]}@example.com"
    first = http.post("/series/muse/subscribe", json={"email": email, "locale": "zh-CN"})
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert data == {
        "series_slug": "muse",
        "email": email,
        "locale": "zh-CN",
        "is_subscribed": True,
    }
    assert "unsubscribe_token" not in first.text

    second = http.post("/series/muse/subscribe", json={"email": email, "locale": "en-US"})
    assert second.status_code == 200, second.text
    assert second.json()["data"]["locale"] == "en-US"
    with db_cursor() as cur:
        cur.execute(
            "SELECT locale, unsubscribe_token FROM email_subscriptions WHERE email=%s AND series_slug='muse'",
            (email,),
        )
        row = cur.fetchone()
    assert row is not None and row["locale"] == "en-US"
    assert row["unsubscribe_token"] not in second.text

    unknown = http.post("/series/nonexistent/subscribe", json={"email": email})
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "RESOURCE_NOT_FOUND"
    assert http.post("/series/world/subscribe", json={"email": email}).status_code == 200
    assert http.post("/series/muse/subscribe", json={"email": "not-an-email"}).status_code == 422
    assert (
        http.post("/series/muse/subscribe", json={"email": email, "locale": "fr-FR"}).status_code
        == 422
    )

    # Account summary requires auth and is strictly per-user.
    assert http.get("/account/summary").status_code == 401
    sum_a = http.get("/account/summary", headers=user_a.headers)
    sum_b = http.get("/account/summary", headers=user_b.headers)
    assert sum_a.status_code == 200 and sum_b.status_code == 200
    data_a, data_b = sum_a.json()["data"], sum_b.json()["data"]
    assert data_a["user"]["email"] == user_a.email
    assert data_b["user"]["email"] == user_b.email
    assert "password_hash" not in sum_a.text and "quota_override" not in sum_a.text
    ids_a = {card["id"] for card in data_a["entitlements"]}
    ids_b = {card["id"] for card in data_b["entitlements"]}
    assert ids_a.isdisjoint(ids_b)
    for data in (data_a, data_b):
        assert len(data["models"]) >= 5
        assert data["usage_today"]["usage_date"]
