"""M4 E2E: public 5-series models, passes preview/redeem, atomicity/idempotency,
tide-pass application-layer duration enforcement, masking/plaintext rules.

Live backend on 127.0.0.1:8000 + shared MySQL 5.7/Redis via root .env tunnel.
Admin credentials come from root .env BOOTSTRAP_ADMIN_* (never printed).
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from conftest import (
    API,
    E2eUser,
    db_cursor,
    register_user,
)

PASS_RE = re.compile(r"^SL-MUSE(-[23456789ABCDEFGHJKMNPQRSTUVWXYZ]{4}){3}$")
PREVIEW_KEYS = {
    "ticket_type",
    "duration_hours",
    "is_unlimited_quota",
    "max_concurrency",
    "quota_config",
    "scope_type",
    "allowed_targets",
    "applicable_models",
}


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


def _redeem_headers(user: E2eUser, key: str | None = None) -> dict[str, str]:
    return {**user.headers, "Idempotency-Key": key or str(uuid.uuid4())}


@pytest.fixture(scope="module")
def user_c(http):
    return register_user(http, "m4c")


@pytest.fixture(scope="module")
def user_d(http):
    return register_user(http, "m4d")


@pytest.fixture(scope="module")
def user_e(http):
    return register_user(http, "m4e")


@pytest.fixture(scope="module")
def user_f(http):
    return register_user(http, "m4f")


def test_public_models_five_series_and_ai_labels(http) -> None:
    response = http.get("/models")
    assert response.status_code == 200, response.text
    items = response.json()["data"]["items"]
    by_key = {item["model_key"]: item for item in items}
    assert {"mirror-rivus", "muse-rivus", "mind-rivus", "sense-rivus", "world-rivus"} <= set(by_key)
    for key in ("mirror-rivus", "muse-rivus", "mind-rivus", "sense-rivus", "world-rivus"):
        model = by_key[key]
        assert model["status"] == "released", key
        assert model["access_type"] == "free", key
        assert model["is_guest_allowed"] is True, key
        assert model["is_download_allowed"] is False, key
        assert model["is_ai_generated"] is True, key
        assert model["non_commercial_notice"], key
        assert model["interaction_mode"] == "voice_direct", key
        assert set(model["delivery_types"]) == {"realtime_stream", "turn_mp4"}, key
        assert model["render_mode"] == "video_mp4", key
        assert model["output_video_mode"] == "2d_video", key
    assert by_key["muse-rivus"]["is_mock"] is False
    for key in ("mirror-rivus", "mind-rivus", "sense-rivus", "world-rivus"):
        assert by_key[key]["is_mock"] is True, key
    raw = response.text.lower()
    for forbidden in ("cteg", "flame", "avatar_params", "param_stream", "3d_render"):
        assert forbidden not in raw
    # 22-path contract: no payment endpoints exposed.
    assert http.get("/payments").status_code == 404
    assert http.post("/payments", json={}).status_code == 404


def test_passes_require_login_and_preview_no_leak(http, admin_user: E2eUser, user_b: E2eUser) -> None:
    body = {"pass_plain": "SL-MUSE-AAAA-BBBB-CCCC"}
    for path in ("/passes/preview", "/passes/redeem"):
        resp = http.post(path, json=body, headers={"Idempotency-Key": str(uuid.uuid4())})
        assert resp.status_code == 401, (path, resp.text)
        assert resp.json()["code"] == "PASS_LOGIN_REQUIRED"
    bad_token = http.post(
        "/passes/preview",
        json=body,
        headers={"Authorization": "Bearer invalid.token.value"},
    )
    assert bad_token.status_code == 401
    assert bad_token.json()["code"] == "PASS_LOGIN_REQUIRED"

    batch_created = _create_batch(
        http,
        admin_user,
        ticket_type="swell_pass",
        scope_type="restricted",
        allowed_targets=["series:muse"],
        quantity=1,
        max_activations=1,
        duration_hours=72,
        batch_name=f"pr-secret-batch-{uuid.uuid4().hex[:8]}",
        note="internal-note-secret-do-not-leak",
    )
    created = batch_created["passes"][0]
    plain = created["pass_plain"]
    assert PASS_RE.match(plain), plain
    assert created["masked_pass"].endswith(plain.split("-")[-1])
    assert "****" in created["masked_pass"]
    assert created["invite_url"].endswith(f"/redeem?pass={plain}")
    batch_name = batch_created["batch"]["batch_name"]

    # Preview: logged in, minimal fields only, no batch/note/counts/other users.
    preview = http.post("/passes/preview", headers=user_b.headers, json={"pass_plain": plain})
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert set(data.keys()) == PREVIEW_KEYS
    assert data["ticket_type"] == "swell_pass"
    assert data["duration_hours"] == 72
    assert data["is_unlimited_quota"] is False
    assert data["scope_type"] == "restricted"
    assert data["allowed_targets"] == ["series:muse"]
    assert any(m["target"] == "series:muse" and m["name_zh"] for m in data["applicable_models"])
    raw_preview = preview.text
    for secret in (batch_name, "internal-note-secret-do-not-leak", plain, "pass_hash", "activated_count", "max_activations", "created_by"):
        assert secret not in raw_preview, f"preview leaked {secret!r}"

    missing = http.post(
        "/passes/preview", headers=user_b.headers, json={"pass_plain": "SL-MUSE-ZZZZ-ZZZZ-ZZZZ"}
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "PASS_NOT_FOUND"

    # Admin list: masked only; DB stores SHA-256 hash, never plaintext.
    listed = http.get(f"/admin/passes?batch_id={batch_created['batch']['id']}", headers=admin_user.headers)
    assert listed.status_code == 200, listed.text
    list_body = listed.json()["data"]
    assert list_body["total"] == 1
    item = list_body["items"][0]
    assert item["masked_pass"] == created["masked_pass"]
    assert "pass_hash" not in item and "pass_plain" not in item
    assert plain not in listed.text

    batches = http.get("/admin/passes/batches", headers=admin_user.headers)
    assert batches.status_code == 200
    batch_ids = {b["id"]: b for b in batches.json()["data"]["items"]}
    assert batch_created["batch"]["id"] in batch_ids
    assert batch_ids[batch_created["batch"]["id"]]["activated_count"] == 0

    with db_cursor() as cur:
        cur.execute("SELECT pass_hash, masked_pass FROM passes WHERE id=%s", (created["id"],))
        row = cur.fetchone()
    assert row is not None
    assert row["pass_hash"] == hashlib.sha256(plain.upper().encode("utf-8")).hexdigest()
    assert row["pass_hash"] != plain


def test_tide_pass_duration_enforced_in_application_layer(http, admin_user: E2eUser) -> None:
    # Tide pass without duration_hours -> 400 (MySQL 5.7 CHECK is not enforced).
    missing = http.post(
        "/admin/passes",
        headers=admin_user.headers,
        json={
            "batch_name": "tide-missing-duration",
            "ticket_type": "tide_pass",
            "scope_type": "restricted",
            "allowed_targets": ["series:muse"],
            "quantity": 1,
        },
    )
    assert missing.status_code == 400, missing.text
    assert missing.json()["code"] == "VALIDATION_ERROR"

    for bad_duration in (0, -1, 8761):
        resp = http.post(
            "/admin/passes",
            headers=admin_user.headers,
            json={
                "batch_name": f"tide-bad-{bad_duration}",
                "ticket_type": "tide_pass",
                "scope_type": "restricted",
                "allowed_targets": ["series:muse"],
                "quantity": 1,
                "duration_hours": bad_duration,
            },
        )
        assert resp.status_code in (400, 422), (bad_duration, resp.text)

    tide = _create_batch(
        http,
        admin_user,
        ticket_type="tide_pass",
        scope_type="restricted",
        allowed_targets=["series:muse"],
        quantity=1,
        duration_hours=8760,
    )
    assert tide["batch"]["duration_hours"] == 8760
    assert tide["batch"]["is_unlimited_quota"] is True
    assert tide["batch"]["max_concurrency"] == 3
    assert tide["batch"]["quota_config"] is None

    # Tide pass with is_unlimited_quota=false requires quota_config.
    tide_limited = http.post(
        "/admin/passes",
        headers=admin_user.headers,
        json={
            "batch_name": "tide-limited-no-quota",
            "ticket_type": "tide_pass",
            "scope_type": "restricted",
            "allowed_targets": ["series:muse"],
            "quantity": 1,
            "duration_hours": 24,
            "is_unlimited_quota": False,
        },
    )
    assert tide_limited.status_code == 400
    assert tide_limited.json()["code"] == "VALIDATION_ERROR"

    # Swell defaults: 168h, unlimited=false, max_concurrency=1, default quota config.
    swell = _create_batch(http, admin_user, ticket_type="swell_pass")
    batch = swell["batch"]
    assert batch["duration_hours"] == 168
    assert batch["is_unlimited_quota"] is False
    assert batch["max_concurrency"] == 1
    assert batch["quota_config"]["daily_turns"] == 20
    assert set(batch["quota_config"]) >= {"daily_turns", "daily_video_seconds", "max_concurrency"}

    # scope/targets consistency and target existence.
    empty_restricted = http.post(
        "/admin/passes",
        headers=admin_user.headers,
        json={
            "batch_name": "bad-scope-1",
            "ticket_type": "swell_pass",
            "scope_type": "restricted",
            "allowed_targets": [],
            "quantity": 1,
        },
    )
    assert empty_restricted.status_code == 400
    nonempty_unrestricted = http.post(
        "/admin/passes",
        headers=admin_user.headers,
        json={
            "batch_name": "bad-scope-2",
            "ticket_type": "swell_pass",
            "scope_type": "unrestricted",
            "allowed_targets": ["series:muse"],
            "quantity": 1,
        },
    )
    assert nonempty_unrestricted.status_code == 400
    unknown_target = http.post(
        "/admin/passes",
        headers=admin_user.headers,
        json={
            "batch_name": "bad-target",
            "ticket_type": "swell_pass",
            "scope_type": "restricted",
            "allowed_targets": ["series:does-not-exist"],
            "quantity": 1,
        },
    )
    assert unknown_target.status_code == 400


def test_redeem_idempotency_entitlement_and_conflicts(http, admin_user: E2eUser, user_c: E2eUser) -> None:
    batch_created = _create_batch(
        http,
        admin_user,
        ticket_type="swell_pass",
        scope_type="restricted",
        allowed_targets=["series:muse"],
        quantity=1,
        max_activations=1,
        duration_hours=48,
    )
    plain = batch_created["passes"][0]["pass_plain"]
    masked = batch_created["passes"][0]["masked_pass"]
    key = str(uuid.uuid4())

    first = http.post(
        "/passes/redeem",
        headers=_redeem_headers(user_c, key),
        json={"pass_plain": plain},
    )
    assert first.status_code == 200, first.text
    assert plain not in first.text
    result = first.json()["data"]
    assert result["is_replayed"] is False
    ent = result["entitlement"]
    assert ent["ticket_type"] == "swell_pass"
    assert ent["status"] == "active"
    assert ent["scope_type"] == "restricted"
    assert ent["allowed_targets"] == ["series:muse"]
    assert ent["is_unlimited_quota"] is False
    assert ent["max_concurrency"] == 1
    assert ent["source_masked_pass"] == masked
    starts = datetime.fromisoformat(ent["starts_at"].replace("Z", "+00:00"))
    expires = datetime.fromisoformat(ent["expires_at"].replace("Z", "+00:00"))
    assert timedelta(hours=47, minutes=55) <= (expires - starts) <= timedelta(hours=48, minutes=5)

    replay = http.post(
        "/passes/redeem",
        headers=_redeem_headers(user_c, key),
        json={"pass_plain": plain},
    )
    assert replay.status_code == 200, replay.text
    replay_data = replay.json()["data"]
    assert replay_data["is_replayed"] is True
    assert replay_data["entitlement"]["id"] == ent["id"]

    conflict = http.post(
        "/passes/redeem",
        headers=_redeem_headers(user_c),
        json={"pass_plain": plain},
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "PASS_ALREADY_REDEEMED"

    summary = http.get("/account/summary", headers=user_c.headers)
    assert summary.status_code == 200, summary.text
    account = summary.json()["data"]
    assert account["user"]["email"] == user_c.email
    assert account["role"] == "user"
    cards = [e for e in account["entitlements"] if e["id"] == ent["id"]]
    assert len(cards) == 1, "idempotent replay must not create extra entitlement cards"
    assert all(card["source_masked_pass"] != plain for card in account["entitlements"])
    assert account["usage_today"]["turns_used"] >= 0
    assert account["usage_today"]["usage_date"]
    assert len(account["models"]) >= 5
    for model in account["models"]:
        assert model["is_ai_generated"] is True and model["non_commercial_notice"]
        assert "can_use_now" in model and "required_action" in model

    with db_cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) AS n FROM pass_redemptions WHERE pass_id=%s AND user_id=%s",
            (batch_created["passes"][0]["id"], user_c.id),
        )
        assert cur.fetchone()["n"] == 1
        cur.execute(
            "SELECT COUNT(*) AS n FROM entitlements WHERE user_id=%s AND id=%s",
            (user_c.id, ent["id"]),
        )
        assert cur.fetchone()["n"] == 1


def test_expired_and_exhausted_passes(http, admin_user: E2eUser, user_b: E2eUser, user_f: E2eUser) -> None:
    expired_batch = _create_batch(
        http,
        admin_user,
        ticket_type="swell_pass",
        duration_hours=24,
        redeem_deadline_at=(datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
        quantity=1,
    )
    expired_plain = expired_batch["passes"][0]["pass_plain"]
    preview_expired = http.post(
        "/passes/preview", headers=user_b.headers, json={"pass_plain": expired_plain}
    )
    assert preview_expired.status_code == 410
    assert preview_expired.json()["code"] == "PASS_EXPIRED"
    redeem_expired = http.post(
        "/passes/redeem",
        headers=_redeem_headers(user_f),
        json={"pass_plain": expired_plain},
    )
    assert redeem_expired.status_code == 410
    assert redeem_expired.json()["code"] == "PASS_EXPIRED"

    single = _create_batch(
        http,
        admin_user,
        ticket_type="swell_pass",
        quantity=1,
        max_activations=1,
        duration_hours=24,
    )
    single_plain = single["passes"][0]["pass_plain"]
    first = http.post(
        "/passes/redeem", headers=_redeem_headers(user_f), json={"pass_plain": single_plain}
    )
    assert first.status_code == 200, first.text
    again = http.post(
        "/passes/redeem", headers=_redeem_headers(user_f), json={"pass_plain": single_plain}
    )
    assert again.status_code == 409
    assert again.json()["code"] == "PASS_ALREADY_REDEEMED"

    preview_exhausted = http.post(
        "/passes/preview", headers=user_b.headers, json={"pass_plain": single_plain}
    )
    assert preview_exhausted.status_code == 409
    assert preview_exhausted.json()["code"] == "PASS_EXHAUSTED"


def test_concurrent_redeem_five_distinct_keys_only_one_succeeds(
    http, admin_user: E2eUser, user_d: E2eUser
) -> None:
    batch_created = _create_batch(
        http, admin_user, ticket_type="swell_pass", quantity=1, max_activations=1, duration_hours=24
    )
    plain = batch_created["passes"][0]["pass_plain"]
    pass_id = batch_created["passes"][0]["id"]
    keys = [str(uuid.uuid4()) for _ in range(5)]
    barrier = threading.Barrier(5)

    def worker(key: str):
        import httpx

        with httpx.Client(base_url=API, timeout=60.0, trust_env=False) as client:
            barrier.wait(timeout=20)
            resp = client.post(
                "/passes/redeem",
                headers={**user_d.headers, "Idempotency-Key": key},
                json={"pass_plain": plain},
            )
            return resp.status_code, resp.json()

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(worker, keys))

    statuses = sorted(code for code, _ in results)
    assert statuses == [200, 409, 409, 409, 409], results
    assert 500 not in statuses
    for code, body in results:
        if code == 409:
            assert body["code"] in {"PASS_ALREADY_REDEEMED", "PASS_EXHAUSTED"}
    with db_cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) AS n FROM pass_redemptions WHERE pass_id=%s AND user_id=%s",
            (pass_id, user_d.id),
        )
        assert cur.fetchone()["n"] == 1
        cur.execute("SELECT activated_count FROM passes WHERE id=%s", (pass_id,))
        assert cur.fetchone()["activated_count"] == 1
        cur.execute("SELECT COUNT(*) AS n FROM entitlements WHERE user_id=%s", (user_d.id,))
        assert cur.fetchone()["n"] == 1


def test_concurrent_redeem_five_same_key_is_idempotent(
    http, admin_user: E2eUser, user_e: E2eUser
) -> None:
    batch_created = _create_batch(
        http, admin_user, ticket_type="swell_pass", quantity=1, max_activations=1, duration_hours=24
    )
    plain = batch_created["passes"][0]["pass_plain"]
    pass_id = batch_created["passes"][0]["id"]
    key = str(uuid.uuid4())
    barrier = threading.Barrier(5)

    def worker(_: int):
        import httpx

        with httpx.Client(base_url=API, timeout=60.0, trust_env=False) as client:
            barrier.wait(timeout=20)
            resp = client.post(
                "/passes/redeem",
                headers={**user_e.headers, "Idempotency-Key": key},
                json={"pass_plain": plain},
            )
            return resp.status_code, resp.json()

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(worker, range(5)))

    assert [code for code, _ in results] == [200, 200, 200, 200, 200], results
    entitlement_ids = {body["data"]["entitlement"]["id"] for _, body in results}
    assert len(entitlement_ids) == 1
    replayed = [body["data"]["is_replayed"] for _, body in results]
    assert replayed.count(False) == 1 and replayed.count(True) == 4
    with db_cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) AS n FROM pass_redemptions WHERE pass_id=%s AND user_id=%s",
            (pass_id, user_e.id),
        )
        assert cur.fetchone()["n"] == 1
        cur.execute("SELECT activated_count FROM passes WHERE id=%s", (pass_id,))
        assert cur.fetchone()["activated_count"] == 1
        cur.execute("SELECT COUNT(*) AS n FROM entitlements WHERE user_id=%s", (user_e.id,))
        assert cur.fetchone()["n"] == 1
