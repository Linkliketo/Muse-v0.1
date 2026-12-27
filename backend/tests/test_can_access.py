"""canAccess / entitlement / quota tests (PRD §4.4, §8.4)."""

from __future__ import annotations

import uuid
from datetime import timedelta

import httpx
from sqlalchemy import select

from app.core.ids import new_uuid
from app.core.time import utcnow
from app.models.entities import Entitlement, ModelVersion, QuotaUsageDaily
from app.services.entitlement_service import select_covering_entitlement
from tests.conftest import StubConsentAsr
from tests.helpers import (
    create_profile,
    promote_to_admin,
    register_user,
    verify_profile_consent,
)

MODEL_ID = "1232aafd-84aa-5a11-8eb6-15560a00fcbb"


async def _admin(api_client: httpx.AsyncClient, db_session, email: str = "admin-ca@example.com"):
    headers, _ = await register_user(api_client, email=email)
    await promote_to_admin(db_session, email)
    return headers


async def _verified_profile(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr, email: str
) -> tuple[dict[str, str], dict, dict]:
    headers, data = await register_user(api_client, email=email)
    profile = await create_profile(api_client, headers)
    await verify_profile_consent(api_client, headers, profile["id"])
    return headers, data, profile


async def _grant_pass(
    api_client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    user_headers: dict[str, str],
    *,
    ticket_type: str = "swell_pass",
    scope_type: str = "restricted",
    allowed_targets: list[str] | None = None,
    duration_hours: int = 24,
    quota_config: dict | None = None,
    max_activations: int = 1,
) -> dict:
    body = {
        "batch_name": f"grant-{uuid.uuid4().hex[:6]}",
        "ticket_type": ticket_type,
        "scope_type": scope_type,
        "allowed_targets": allowed_targets
        if allowed_targets is not None
        else (["model:muse-rivus"] if scope_type == "restricted" else []),
        "quantity": 1,
        "max_activations": max_activations,
        "duration_hours": duration_hours,
    }
    if quota_config is not None:
        body["quota_config"] = quota_config
    created = await api_client.post("/api/v1/admin/passes", headers=admin_headers, json=body)
    assert created.status_code == 201, created.text
    plain = created.json()["data"]["passes"][0]["pass_plain"]
    redeemed = await api_client.post(
        "/api/v1/passes/redeem",
        headers={**user_headers, "Idempotency-Key": str(uuid.uuid4())},
        json={"pass_plain": plain},
    )
    assert redeemed.status_code == 200, redeemed.text
    return redeemed.json()["data"]["entitlement"]


async def _set_usage(db_session, user_id: str, turns_used: int) -> None:
    today = utcnow().date()
    row = await db_session.scalar(
        select(QuotaUsageDaily).where(
            QuotaUsageDaily.user_id == user_id, QuotaUsageDaily.usage_date == today
        )
    )
    now = utcnow()
    if row is None:
        row = QuotaUsageDaily(
            id=new_uuid(),
            user_id=user_id,
            guest_session_id=None,
            subject_ip=None,
            usage_date=today,
            turns_used=turns_used,
            video_seconds_used=0,
            created_at=now,
            updated_at=now,
        )
        db_session.add(row)
    else:
        row.turns_used = turns_used
        row.updated_at = now
    await db_session.commit()


async def _create_session(api_client: httpx.AsyncClient, headers: dict, profile_id: str):
    return await api_client.post(
        "/api/v1/sessions",
        headers=headers,
        json={
            "persona_profile_id": profile_id,
            "interaction_mode": "voice_direct",
            "delivery_type": "turn_mp4",
            "locale": "zh-CN",
        },
    )


async def test_pass_required_switches_from_pass_required_to_allowed(
    api_client: httpx.AsyncClient, db_session, stub_asr: StubConsentAsr
) -> None:
    headers, user_data, profile = await _verified_profile(
        api_client, stub_asr, "ca-passreq@example.com"
    )
    admin_headers = await _admin(api_client, db_session)
    model = await db_session.get(ModelVersion, MODEL_ID)
    model.access_type = "pass_required"
    await db_session.commit()

    denied = await _create_session(api_client, headers, profile["id"])
    assert denied.status_code == 403
    assert denied.json()["code"] == "PASS_REQUIRED"

    listed = await api_client.get("/api/v1/models", headers=headers)
    item = next(m for m in listed.json()["data"]["items"] if m["model_key"] == "muse-rivus")
    assert item["can_use_now"] is False
    assert item["required_action"] == "redeem_pass"
    assert item["is_ai_generated"] is True
    assert item["non_commercial_notice"]

    ent = await _grant_pass(api_client, admin_headers, headers)
    assert ent["status"] == "active"

    allowed = await _create_session(api_client, headers, profile["id"])
    assert allowed.status_code == 201, allowed.text
    data = allowed.json()["data"]
    assert data["is_ai_generated"] is True
    assert data["non_commercial_notice"]

    listed2 = await api_client.get("/api/v1/models", headers=headers)
    item2 = next(m for m in listed2.json()["data"]["items"] if m["model_key"] == "muse-rivus")
    assert item2["can_use_now"] is True
    assert item2["required_action"] == "none"

    summary = await api_client.get("/api/v1/account/summary", headers=headers)
    assert summary.status_code == 200
    summary_data = summary.json()["data"]
    assert summary_data["user"]["email"] == "ca-passreq@example.com"
    assert summary_data["role"] == "user"
    assert len(summary_data["entitlements"]) == 1
    card = summary_data["entitlements"][0]
    assert card["id"] == ent["id"]
    assert card["status"] == "active"
    assert card["source_masked_pass"].startswith("SL-MUSE-")
    assert summary_data["usage_today"]["turns_used"] == 0
    assert summary_data["usage_today"]["video_seconds_used"] == 0
    assert all(m["is_ai_generated"] is True for m in summary_data["models"])
    assert summary_data["usage_today"]["usage_date"] == utcnow().date().isoformat()
    assert user_data["user"]["id"]


async def test_expired_revoked_and_non_covering_entitlements(
    api_client: httpx.AsyncClient, db_session, stub_asr: StubConsentAsr
) -> None:
    headers, _, profile = await _verified_profile(
        api_client, stub_asr, "ca-errors@example.com"
    )
    admin_headers = await _admin(api_client, db_session)
    model = await db_session.get(ModelVersion, MODEL_ID)
    model.access_type = "pass_required"
    await db_session.commit()

    # Covering but expired -> ENTITLEMENT_EXPIRED and status expired in account summary.
    ent = await _grant_pass(api_client, admin_headers, headers)
    ent_row = await db_session.get(Entitlement, ent["id"])
    ent_row.expires_at = utcnow() - timedelta(minutes=1)
    await db_session.commit()
    expired = await _create_session(api_client, headers, profile["id"])
    assert expired.status_code == 403
    assert expired.json()["code"] == "ENTITLEMENT_EXPIRED"
    summary = await api_client.get("/api/v1/account/summary", headers=headers)
    cards = summary.json()["data"]["entitlements"]
    assert cards[0]["status"] == "expired"

    # Revoked covering -> not valid and not "expired" -> PASS_REQUIRED.
    ent_row.status = "revoked"
    await db_session.commit()
    revoked = await _create_session(api_client, headers, profile["id"])
    assert revoked.status_code == 403
    assert revoked.json()["code"] == "PASS_REQUIRED"
    cards = (await api_client.get("/api/v1/account/summary", headers=headers)).json()[
        "data"
    ]["entitlements"]
    assert cards[0]["status"] == "revoked"

    # Active entitlement scoped to another series does not cover Muse.
    ent_row.status = "active"
    ent_row.expires_at = utcnow() + timedelta(hours=2)
    await db_session.commit()
    other_scope = await _grant_pass(
        api_client,
        admin_headers,
        headers,
        allowed_targets=["series:mirror"],
    )
    assert other_scope["status"] == "active"
    non_covering = await _create_session(api_client, headers, profile["id"])
    # Original first entitlement is active and covering again -> allowed.
    assert non_covering.status_code == 201


async def test_non_covering_only_is_pass_required(
    api_client: httpx.AsyncClient, db_session, stub_asr: StubConsentAsr
) -> None:
    headers, _, profile = await _verified_profile(
        api_client, stub_asr, "ca-scope@example.com"
    )
    admin_headers = await _admin(api_client, db_session)
    model = await db_session.get(ModelVersion, MODEL_ID)
    model.access_type = "pass_required"
    await db_session.commit()
    await _grant_pass(api_client, admin_headers, headers, allowed_targets=["series:mirror"])
    denied = await _create_session(api_client, headers, profile["id"])
    assert denied.status_code == 403
    assert denied.json()["code"] == "PASS_REQUIRED"


async def test_unrestricted_tide_skips_quota_and_respects_status_gate(
    api_client: httpx.AsyncClient, db_session, stub_asr: StubConsentAsr
) -> None:
    headers, data, profile = await _verified_profile(
        api_client, stub_asr, "ca-tide@example.com"
    )
    admin_headers = await _admin(api_client, db_session)
    model = await db_session.get(ModelVersion, MODEL_ID)
    model.access_type = "pass_required"
    await db_session.commit()

    ent = await _grant_pass(
        api_client,
        admin_headers,
        headers,
        ticket_type="tide_pass",
        scope_type="unrestricted",
        allowed_targets=[],
        duration_hours=24,
    )
    assert ent["ticket_type"] == "tide_pass"
    assert ent["is_unlimited_quota"] is True
    assert ent["allowed_targets"] == []
    await _set_usage(db_session, data["user"]["id"], 99999)
    allowed = await _create_session(api_client, headers, profile["id"])
    assert allowed.status_code == 201, allowed.text

    model.status = "maintenance"
    await db_session.commit()
    maintenance = await _create_session(api_client, headers, profile["id"])
    assert maintenance.status_code == 403
    assert maintenance.json()["code"] == "MODEL_NOT_AVAILABLE"
    listed = await api_client.get("/api/v1/models", headers=headers)
    item = next(m for m in listed.json()["data"]["items"] if m["model_key"] == "muse-rivus")
    assert item["can_use_now"] is False
    assert item["required_action"] == "maintenance"


async def test_multiple_entitlements_choose_best_and_never_stack(
    api_client: httpx.AsyncClient, db_session, stub_asr: StubConsentAsr
) -> None:
    headers, data, profile = await _verified_profile(
        api_client, stub_asr, "ca-stack@example.com"
    )
    admin_headers = await _admin(api_client, db_session)
    model = await db_session.get(ModelVersion, MODEL_ID)
    model.access_type = "free"
    model.free_user_quota = None
    await db_session.commit()

    def quota(turns: int) -> dict:
        return {"daily_turns": turns, "daily_video_seconds": 60, "max_concurrency": 1}

    await _set_usage(db_session, data["user"]["id"], 3)
    await _grant_pass(api_client, admin_headers, headers, quota_config=quota(2))
    low_only = await _create_session(api_client, headers, profile["id"])
    assert low_only.status_code == 429
    assert low_only.json()["code"] == "QUOTA_EXCEEDED"

    await _grant_pass(api_client, admin_headers, headers, quota_config=quota(5))
    allowed = await _create_session(api_client, headers, profile["id"])
    assert allowed.status_code == 201, allowed.text

    # Not stacked: 5 is the max (not 7), so usage=5 is rejected.
    await _set_usage(db_session, data["user"]["id"], 5)
    exhausted = await _create_session(api_client, headers, profile["id"])
    assert exhausted.status_code == 429
    assert exhausted.json()["code"] == "QUOTA_EXCEEDED"


async def test_free_user_quota_and_free_pass_upgrade(
    api_client: httpx.AsyncClient, db_session, stub_asr: StubConsentAsr
) -> None:
    headers, data, profile = await _verified_profile(
        api_client, stub_asr, "ca-free@example.com"
    )
    admin_headers = await _admin(api_client, db_session)
    model = await db_session.get(ModelVersion, MODEL_ID)
    model.access_type = "free"
    model.free_user_quota = {
        "daily_turns": 1,
        "daily_video_seconds": 30,
        "max_concurrency": 1,
    }
    await db_session.commit()
    await _set_usage(db_session, data["user"]["id"], 1)
    denied = await _create_session(api_client, headers, profile["id"])
    assert denied.status_code == 429
    assert denied.json()["code"] == "QUOTA_EXCEEDED"

    # Covering swell pass upgrades the free user's daily limit to 5.
    await _grant_pass(
        api_client,
        admin_headers,
        headers,
        quota_config={"daily_turns": 5, "daily_video_seconds": 60, "max_concurrency": 1},
    )
    allowed = await _create_session(api_client, headers, profile["id"])
    assert allowed.status_code == 201, allowed.text


def test_unit_entitlement_selection_tie_break_and_unrestricted_status():
    now = utcnow()
    model = ModelVersion(
        id="m", series_id="s", model_key="muse-rivus", version_tag="0.1.0", tier="rivus",
        status="trial", access_type="pass_required", is_guest_allowed=True,
        display_name_zh="M", display_name_en="M", interaction_mode="voice_direct",
        delivery_types=["turn_mp4"], input_modalities=["audio"],
        output_modalities=["video"], provider_type="in_house", adapter_type="video_mp4",
        render_mode="video_mp4", is_zh_supported=True, is_download_allowed=False, is_mock=False,
    )

    def ent(ent_id, **kw):
        defaults = dict(
            id=ent_id,
            user_id="u",
            redemption_id=None,
            ticket_type="swell_pass",
            is_unlimited_quota=False,
            max_concurrency=1,
            scope_type="restricted",
            allowed_targets=["model:muse-rivus"],
            quota_config={"daily_turns": 10, "daily_video_seconds": 60, "max_concurrency": 1},
            status="active",
            starts_at=now - timedelta(hours=1),
            expires_at=now + timedelta(hours=2),
            created_at=now,
        )
        defaults.update(kw)
        return Entitlement(**defaults)

    # Swell tie on daily_turns -> earliest expires_at wins.
    later = ent("later", expires_at=now + timedelta(hours=3))
    earlier = ent("earlier", expires_at=now + timedelta(hours=2))
    selected, has_expired = select_covering_entitlement([later, earlier], model, "muse", now)
    assert selected.id == "earlier"
    assert has_expired is False

    # Tide beats swell regardless of quota.
    tide = ent("tide", ticket_type="tide_pass", is_unlimited_quota=True, quota_config=None)
    selected, _ = select_covering_entitlement([earlier, tide], model, "muse", now)
    assert selected.id == "tide"

    # Expired covering -> (None, True); non-covering active -> (None, False).
    expired = ent("expired", expires_at=now - timedelta(seconds=1))
    selected, has_expired = select_covering_entitlement([expired], model, "muse", now)
    assert selected is None and has_expired is True
    other = ent("other", allowed_targets=["series:mirror"])
    selected, has_expired = select_covering_entitlement([other], model, "muse", now)
    assert selected is None and has_expired is False

    # Unrestricted covers published trial/released models only (never draft/internal).
    unrestricted = ent("unr", scope_type="unrestricted", allowed_targets=[])
    selected, _ = select_covering_entitlement([unrestricted], model, "muse", now)
    assert selected is not None
    model.status = "draft"
    selected, _ = select_covering_entitlement([unrestricted], model, "muse", now)
    assert selected is None
    model.status = "maintenance"
    selected, _ = select_covering_entitlement([unrestricted], model, "muse", now)
    assert selected is None
    model.status = "released"
    selected, _ = select_covering_entitlement([unrestricted], model, "muse", now)
    assert selected is not None


async def test_account_summary_requires_auth_and_ai_headers_on_media(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr
) -> None:
    unauth = await api_client.get("/api/v1/account/summary")
    assert unauth.status_code == 401
    assert unauth.json()["code"] == "AUTH_REQUIRED"

    headers, _, profile = await _verified_profile(api_client, stub_asr, "ca-media@example.com")
    media = await api_client.get(profile["portrait_url"], headers=headers)
    assert media.status_code == 200
    assert media.headers.get("x-ai-generated") == "true"
    assert media.headers.get("x-non-commercial") == "true"
