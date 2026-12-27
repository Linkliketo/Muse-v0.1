"""Pass preview/redeem and admin generation tests (PRD Ch8, contract v0.2.0)."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta

import httpx
from fastapi import FastAPI
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.ids import new_uuid
from app.core.time import utcnow
from app.models.entities import (
    Entitlement,
    ModelVersion,
    Pass,
    PassBatch,
    PassRedemption,
)
from app.services.pass_codes import hash_pass_plain
from tests.helpers import (
    FakeRedis,
    promote_to_admin,
    register_user,
)

PASS_REGEX = re.compile(r"^SL-MUSE-[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{4}(?:-[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{4}){2}$")


async def _admin(api_client: httpx.AsyncClient, db_session, email: str = "admin-pass@example.com"):
    headers, data = await register_user(api_client, email=email)
    await promote_to_admin(db_session, email)
    return headers, data


async def _create_batch(
    client: httpx.AsyncClient, admin_headers: dict[str, str], **overrides
) -> dict:
    body = {
        "batch_name": "M4 Test Batch",
        "ticket_type": "swell_pass",
        "scope_type": "restricted",
        "allowed_targets": ["model:muse-rivus"],
        "quantity": 1,
    }
    body.update(overrides)
    response = await client.post("/api/v1/admin/passes", headers=admin_headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def _user(client: httpx.AsyncClient, email: str) -> tuple[dict[str, str], dict]:
    return await register_user(client, email=email)


async def _redeem(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    plain: str,
    key: str | None = None,
) -> httpx.Response:
    headers = dict(headers)
    headers["Idempotency-Key"] = key or str(uuid.uuid4())
    return await client.post(
        "/api/v1/passes/redeem", headers=headers, json={"pass_plain": plain}
    )


async def test_admin_generates_batches_and_lists_are_masked(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers, _ = await _admin(api_client, db_session)
    data = await _create_batch(
        api_client, admin_headers, batch_name="Swell batch", quantity=2, note="internal note"
    )
    batch = data["batch"]
    assert batch["batch_name"] == "Swell batch"
    assert batch["note"] == "internal note"
    assert batch["ticket_type"] == "swell_pass"
    assert batch["duration_hours"] == 168
    assert batch["is_unlimited_quota"] is False
    assert batch["max_concurrency"] == 1
    assert batch["quantity"] == 2
    assert batch["activated_count"] == 0
    assert batch["quota_config"]["daily_turns"] >= 0
    assert set(batch["quota_config"].keys()) == {
        "daily_turns",
        "daily_video_seconds",
        "max_concurrency",
    }

    passes = data["passes"]
    assert len(passes) == 2
    for item in passes:
        assert PASS_REGEX.match(item["pass_plain"]), item["pass_plain"]
        assert not any(ch in item["pass_plain"][8:] for ch in "01IOL")
        assert item["masked_pass"].startswith("SL-MUSE-****-****-")
        assert item["masked_pass"] != item["pass_plain"]
        assert item["status"] == "unused"
        assert item["invite_url"].endswith(f"/redeem?pass={item['pass_plain']}")

    # Admin list: masked only, no plaintext anywhere.
    listed = await api_client.get(
        f"/api/v1/admin/passes?batch_id={batch['id']}", headers=admin_headers
    )
    assert listed.status_code == 200
    body = listed.json()
    assert body["data"]["total"] == 2
    assert len(body["data"]["items"]) == 2
    for item in passes:
        assert item["pass_plain"] not in listed.text
    for item in body["data"]["items"]:
        assert "pass_plain" not in item
        assert "pass_hash" not in item
        assert item["masked_pass"].startswith("SL-MUSE-")
        assert item["activated_count"] == 0
        assert item["max_activations"] == 1

    batches = await api_client.get("/api/v1/admin/passes/batches", headers=admin_headers)
    assert batches.status_code == 200
    assert batches.json()["data"]["items"][0]["id"] == batch["id"]

    # Tide pass defaults: unlimited true, max_concurrency 3, duration required.
    tide = await _create_batch(
        api_client,
        admin_headers,
        ticket_type="tide_pass",
        duration_hours=48,
        batch_name="Tide batch",
    )
    assert tide["batch"]["is_unlimited_quota"] is True
    assert tide["batch"]["max_concurrency"] == 3
    assert tide["batch"]["duration_hours"] == 48
    assert tide["batch"]["ticket_type"] == "tide_pass"


async def test_admin_pass_generation_permissions_and_validation(
    api_client: httpx.AsyncClient, db_session
) -> None:
    user_headers, _ = await _user(api_client, "normal-pass@example.com")
    admin_headers, _ = await _admin(api_client, db_session)

    unauth = await api_client.post(
        "/api/v1/admin/passes",
        json={
            "batch_name": "x",
            "ticket_type": "swell_pass",
            "scope_type": "restricted",
            "allowed_targets": ["model:muse-rivus"],
            "quantity": 1,
        },
    )
    assert unauth.status_code == 401
    assert unauth.json()["code"] == "AUTH_REQUIRED"
    forbidden = await api_client.post(
        "/api/v1/admin/passes",
        headers=user_headers,
        json={
            "batch_name": "x",
            "ticket_type": "swell_pass",
            "scope_type": "restricted",
            "allowed_targets": ["model:muse-rivus"],
            "quantity": 1,
        },
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "AUTH_FORBIDDEN"

    base = {
        "batch_name": "Invalid",
        "ticket_type": "swell_pass",
        "scope_type": "restricted",
        "allowed_targets": ["model:muse-rivus"],
        "quantity": 1,
    }

    # Tide pass without duration -> 400 VALIDATION_ERROR (app layer).
    tide_missing = dict(base, ticket_type="tide_pass")
    resp = await api_client.post("/api/v1/admin/passes", headers=admin_headers, json=tide_missing)
    assert resp.status_code == 400
    assert resp.json()["code"] == "VALIDATION_ERROR"

    # Tide duration out of range -> Pydantic 422.
    for bad_duration in (0, 8761):
        resp = await api_client.post(
            "/api/v1/admin/passes",
            headers=admin_headers,
            json=dict(tide_missing, duration_hours=bad_duration),
        )
        assert resp.status_code == 422

    # Restricted empty targets / unrestricted non-empty targets -> 400.
    resp = await api_client.post(
        "/api/v1/admin/passes",
        headers=admin_headers,
        json=dict(base, allowed_targets=[]),
    )
    assert resp.status_code == 400
    resp = await api_client.post(
        "/api/v1/admin/passes",
        headers=admin_headers,
        json=dict(base, scope_type="unrestricted"),
    )
    assert resp.status_code == 400

    # Unknown target -> 400.
    resp = await api_client.post(
        "/api/v1/admin/passes",
        headers=admin_headers,
        json=dict(base, allowed_targets=["model:does-not-exist"]),
    )
    assert resp.status_code == 400

    # Bad pattern / quantity / scope -> 422.
    for bad in (
        dict(base, allowed_targets=["bad-target"]),
        dict(base, quantity=0),
        dict(base, quantity=5001),
        dict(base, scope_type="everyone"),
    ):
        resp = await api_client.post("/api/v1/admin/passes", headers=admin_headers, json=bad)
        assert resp.status_code == 422

    # Tide unlimited=false without quota_config -> 400.
    resp = await api_client.post(
        "/api/v1/admin/passes",
        headers=admin_headers,
        json=dict(
            base,
            ticket_type="tide_pass",
            duration_hours=24,
            is_unlimited_quota=False,
        ),
    )
    assert resp.status_code == 400


async def test_preview_minimal_fields_and_auth_errors(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers, _ = await _admin(api_client, db_session)
    batch = await _create_batch(
        api_client,
        admin_headers,
        allowed_targets=["model:muse-rivus", "series:muse"],
        note="secret batch note",
    )
    plain = batch["passes"][0]["pass_plain"]
    user_headers, _ = await _user(api_client, "preview@example.com")

    # Unauthenticated / invalid token -> 401 PASS_LOGIN_REQUIRED.
    no_auth = await api_client.post("/api/v1/passes/preview", json={"pass_plain": plain})
    assert no_auth.status_code == 401
    assert no_auth.json()["code"] == "PASS_LOGIN_REQUIRED"
    bad_auth = await api_client.post(
        "/api/v1/passes/preview",
        headers={"Authorization": "Bearer invalid-token"},
        json={"pass_plain": plain},
    )
    assert bad_auth.status_code == 401
    assert bad_auth.json()["code"] == "PASS_LOGIN_REQUIRED"

    preview = await api_client.post(
        "/api/v1/passes/preview", headers=user_headers, json={"pass_plain": plain}
    )
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    for forbidden_key in (
        "batch_name",
        "note",
        "activated_count",
        "max_activations",
        "pass_plain",
        "source_masked_pass",
    ):
        assert forbidden_key not in data
    assert "secret batch note" not in preview.text
    assert data["ticket_type"] == "swell_pass"
    assert data["duration_hours"] == 168
    assert data["is_unlimited_quota"] is False
    assert data["max_concurrency"] == 1
    assert data["scope_type"] == "restricted"
    assert data["allowed_targets"] == ["model:muse-rivus", "series:muse"]
    names = {m["name_en"] for m in data["applicable_models"]}
    assert "Muse · Rivus" in names
    assert "Muse" in names

    # Lowercase input normalizes before hashing.
    lower = await api_client.post(
        "/api/v1/passes/preview", headers=user_headers, json={"pass_plain": plain.lower()}
    )
    assert lower.status_code == 200

    missing = await api_client.post(
        "/api/v1/passes/preview",
        headers=user_headers,
        json={"pass_plain": "SL-MUSE-AAAA-BBBB-CCCC"},
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "PASS_NOT_FOUND"


async def _insert_model(db_session, *, model_key: str, status: str, name: str) -> None:
    now = utcnow()
    model = ModelVersion(
        id=new_uuid(),
        series_id="f4c7526b-916a-5d36-b9f5-d73c3c828a6b",
        model_key=model_key,
        version_tag="0.0.1",
        tier="rivus",
        status=status,
        access_type="free",
        is_guest_allowed=True,
        free_guest_quota=None,
        free_user_quota=None,
        default_quota_config=None,
        display_name_zh=name,
        display_name_en=name,
        description_zh=None,
        description_en=None,
        interaction_mode="voice_direct",
        delivery_types=["turn_mp4"],
        input_modalities=["audio"],
        output_modalities=["text", "audio", "video"],
        output_video_mode="2d_video",
        provider_type="in_house",
        adapter_type="video_mp4",
        render_mode="video_mp4",
        is_zh_supported=True,
        is_download_allowed=False,
        is_mock=False,
        engine_config=None,
        request_timeout_ms=None,
        inference_backend_id=None,
        scheduled_publish_at=None,
        published_at=None,
        created_at=now,
        updated_at=now,
    )
    db_session.add(model)
    await db_session.commit()


async def test_preview_does_not_leak_draft_or_internal_models(
    api_client: httpx.AsyncClient, db_session
) -> None:
    await _insert_model(db_session, model_key="muse-draft", status="draft", name="Secret Draft")
    await _insert_model(db_session, model_key="muse-internal", status="internal", name="Secret Internal")
    admin_headers, _ = await _admin(api_client, db_session)
    batch = await _create_batch(
        api_client,
        admin_headers,
        allowed_targets=["model:muse-draft", "model:muse-internal"],
    )
    plain = batch["passes"][0]["pass_plain"]
    user_headers, _ = await _user(api_client, "noleak@example.com")
    preview = await api_client.post(
        "/api/v1/passes/preview", headers=user_headers, json={"pass_plain": plain}
    )
    assert preview.status_code == 200
    data = preview.json()["data"]
    assert data["allowed_targets"] == []
    assert data["applicable_models"] == []
    assert "Secret Draft" not in preview.text
    assert "muse-draft" not in preview.text
    assert "Secret Internal" not in preview.text

    # Mixed visible + hidden: only visible target returned.
    mixed = await _create_batch(
        api_client,
        admin_headers,
        allowed_targets=["model:muse-rivus", "model:muse-draft"],
    )
    mixed_preview = await api_client.post(
        "/api/v1/passes/preview",
        headers=user_headers,
        json={"pass_plain": mixed["passes"][0]["pass_plain"]},
    )
    mixed_data = mixed_preview.json()["data"]
    assert mixed_data["allowed_targets"] == ["model:muse-rivus"]
    assert [m["model_key"] for m in mixed_data["applicable_models"]] == ["muse-rivus"]


async def test_preview_state_errors(api_client: httpx.AsyncClient, db_session) -> None:
    admin_headers, _ = await _admin(api_client, db_session)
    user_a, data_a = await _user(api_client, "state-a@example.com")
    user_b, _ = await _user(api_client, "state-b@example.com")
    created = await _create_batch(api_client, admin_headers, max_activations=2)
    pass_id = created["passes"][0]["id"]
    plain = created["passes"][0]["pass_plain"]
    pass_row = await db_session.get(Pass, pass_id)

    pass_row.status = "revoked"
    await db_session.commit()
    revoked = await api_client.post(
        "/api/v1/passes/preview", headers=user_a, json={"pass_plain": plain}
    )
    assert revoked.status_code == 403
    assert revoked.json()["code"] == "PASS_REVOKED"

    pass_row.status = "unused"
    pass_row.redeem_deadline_at = utcnow() - timedelta(hours=1)
    await db_session.commit()
    expired = await api_client.post(
        "/api/v1/passes/preview", headers=user_a, json={"pass_plain": plain}
    )
    assert expired.status_code == 410
    assert expired.json()["code"] == "PASS_EXPIRED"

    pass_row.redeem_deadline_at = None
    pass_row.activated_count = 2
    await db_session.commit()
    exhausted = await api_client.post(
        "/api/v1/passes/preview", headers=user_a, json={"pass_plain": plain}
    )
    assert exhausted.status_code == 409
    assert exhausted.json()["code"] == "PASS_EXHAUSTED"

    pass_row.activated_count = 0
    pass_row.status = "unused"
    await db_session.commit()
    redeemed = await _redeem(api_client, user_a, plain)
    assert redeemed.status_code == 200
    already = await api_client.post(
        "/api/v1/passes/preview", headers=user_a, json={"pass_plain": plain}
    )
    assert already.status_code == 409
    assert already.json()["code"] == "PASS_ALREADY_REDEEMED"
    other = await api_client.post(
        "/api/v1/passes/preview", headers=user_b, json={"pass_plain": plain}
    )
    assert other.status_code == 200


async def test_redeem_success_idempotency_and_conflicts(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers, _ = await _admin(api_client, db_session)
    created = await _create_batch(
        api_client,
        admin_headers,
        duration_hours=24,
        quantity=1,
        max_activations=1,
        quota_config={"daily_turns": 10, "daily_video_seconds": 60, "max_concurrency": 1},
    )
    plain = created["passes"][0]["pass_plain"]
    masked = created["passes"][0]["masked_pass"]
    user_a, data_a = await _user(api_client, "redeem-a@example.com")
    user_b, _ = await _user(api_client, "redeem-b@example.com")

    # Auth / header validation.
    no_auth = await api_client.post(
        "/api/v1/passes/redeem",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        json={"pass_plain": plain},
    )
    assert no_auth.status_code == 401
    assert no_auth.json()["code"] == "PASS_LOGIN_REQUIRED"
    missing_key = await api_client.post(
        "/api/v1/passes/redeem", headers=user_a, json={"pass_plain": plain}
    )
    assert missing_key.status_code == 422
    bad_key = await api_client.post(
        "/api/v1/passes/redeem",
        headers={**user_a, "Idempotency-Key": "not-a-uuid"},
        json={"pass_plain": plain},
    )
    assert bad_key.status_code == 422

    key1 = str(uuid.uuid4())
    first = await _redeem(api_client, user_a, plain, key1)
    assert first.status_code == 200, first.text
    result = first.json()["data"]
    assert result["is_replayed"] is False
    ent = result["entitlement"]
    assert ent["ticket_type"] == "swell_pass"
    assert ent["status"] == "active"
    assert ent["scope_type"] == "restricted"
    assert ent["allowed_targets"] == ["model:muse-rivus"]
    assert ent["is_unlimited_quota"] is False
    assert ent["max_concurrency"] == 1
    assert ent["quota_config"]["daily_turns"] == 10
    assert ent["source_masked_pass"] == masked
    from datetime import datetime

    starts = datetime.fromisoformat(ent["starts_at"])
    expires = datetime.fromisoformat(ent["expires_at"])
    assert abs((expires - starts).total_seconds() - 24 * 3600) < 5

    # Idempotent replay with same key returns original entitlement.
    replay = await _redeem(api_client, user_a, plain, key1)
    assert replay.status_code == 200
    replay_data = replay.json()["data"]
    assert replay_data["is_replayed"] is True
    assert replay_data["entitlement"]["id"] == ent["id"]

    # DB state: one entitlement, one redemption, pass marked used.
    ent_count = await db_session.scalar(
        select(func.count()).select_from(Entitlement).where(Entitlement.user_id == data_a["user"]["id"])
    )
    assert ent_count == 1
    pass_row = await db_session.get(Pass, created["passes"][0]["id"])
    await db_session.refresh(pass_row)
    assert pass_row.activated_count == 1
    assert pass_row.status == "used"

    # Same account with a different key -> already redeemed.
    again = await _redeem(api_client, user_a, plain, str(uuid.uuid4()))
    assert again.status_code == 409
    assert again.json()["code"] == "PASS_ALREADY_REDEEMED"

    # Other account -> exhausted (max_activations=1).
    other = await _redeem(api_client, user_b, plain, str(uuid.uuid4()))
    assert other.status_code == 409
    assert other.json()["code"] == "PASS_EXHAUSTED"

    # Replay still works even after the pass is exhausted.
    replay2 = await _redeem(api_client, user_a, plain, key1)
    assert replay2.status_code == 200
    assert replay2.json()["data"]["is_replayed"] is True


async def test_redeem_multi_activation_and_tide_snapshot(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers, _ = await _admin(api_client, db_session)
    created = await _create_batch(
        api_client,
        admin_headers,
        ticket_type="tide_pass",
        duration_hours=48,
        max_activations=2,
        batch_name="Tide 2",
    )
    plain = created["passes"][0]["pass_plain"]
    user_a, _ = await _user(api_client, "tide-a@example.com")
    user_b, _ = await _user(api_client, "tide-b@example.com")
    user_c, _ = await _user(api_client, "tide-c@example.com")

    a = await _redeem(api_client, user_a, plain, str(uuid.uuid4()))
    assert a.status_code == 200, a.text
    ent = a.json()["data"]["entitlement"]
    assert ent["ticket_type"] == "tide_pass"
    assert ent["is_unlimited_quota"] is True
    assert ent["max_concurrency"] == 3
    assert ent["quota_config"] is None

    b = await _redeem(api_client, user_b, plain, str(uuid.uuid4()))
    assert b.status_code == 200
    assert b.json()["data"]["entitlement"]["id"] != ent["id"]

    c = await _redeem(api_client, user_c, plain, str(uuid.uuid4()))
    assert c.status_code == 409
    assert c.json()["code"] == "PASS_EXHAUSTED"

    pass_row = await db_session.get(Pass, created["passes"][0]["id"])
    await db_session.refresh(pass_row)
    assert pass_row.activated_count == 2
    assert pass_row.status == "used"


async def test_pass_rate_limit_and_failure_lockout(
    api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    fake = FakeRedis()
    api_app.state.resources.redis_cache = fake
    settings: Settings = api_app.state.settings
    settings.rate_limit_enabled = True
    settings.register_ip_limit_per_minute = 100
    settings.pass_rate_limit_per_minute = 5
    settings.pass_failure_lock_threshold = 10
    settings.pass_failure_lock_seconds = 1800
    user_headers, _ = await _user(api_client, "ratelimit-pass@example.com")

    missing = {"pass_plain": "SL-MUSE-AAAA-BBBB-CCCC"}
    for _ in range(5):
        resp = await api_client.post(
            "/api/v1/passes/preview", headers=user_headers, json=missing
        )
        assert resp.status_code == 404
    blocked = await api_client.post("/api/v1/passes/preview", headers=user_headers, json=missing)
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "AUTH_RATE_LIMITED"

    # Separate user with high per-minute limit to exercise the 10-failure lock.
    settings.pass_rate_limit_per_minute = 100
    user2, _ = await _user(api_client, "lockout-pass@example.com")
    for _ in range(10):
        resp = await api_client.post("/api/v1/passes/preview", headers=user2, json=missing)
        assert resp.status_code == 404
    locked = await api_client.post("/api/v1/passes/preview", headers=user2, json=missing)
    assert locked.status_code == 429
    assert locked.json()["code"] == "AUTH_RATE_LIMITED"
    assert locked.headers.get("retry-after")


async def test_pass_hash_storage_and_unique_constraints(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers, _ = await _admin(api_client, db_session)
    created = await _create_batch(api_client, admin_headers, quantity=2, max_activations=1)
    plain = created["passes"][0]["pass_plain"]
    pass_row = await db_session.get(Pass, created["passes"][0]["id"])
    assert pass_row.pass_hash == hash_pass_plain(plain)
    assert pass_row.pass_hash != plain
    assert pass_row.masked_pass != plain
    # Plaintext is not stored anywhere in passes table.
    rows = (await db_session.scalars(select(Pass))).all()
    for row in rows:
        assert plain not in row.masked_pass
        assert row.pass_hash != plain
    # No plaintext stored in batches either.
    batches = (await db_session.scalars(select(PassBatch))).all()
    for batch in batches:
        assert plain not in (batch.note or "")
    # pass_redemptions rows are created only on redeem.
    redemptions = await db_session.scalar(select(func.count()).select_from(PassRedemption))
    assert redemptions == 0
