"""M6 platform routing tests: optional model_version_id, mock engines, series accuracy."""

from __future__ import annotations

import uuid

import httpx
from sqlalchemy import func, select

from app.models.entities import ModelVersion, Session
from tests.conftest import StubConsentAsr
from tests.helpers import (
    FakeModelBridgeClient,
    create_profile,
    promote_to_admin,
    register_user,
    verify_profile_consent,
)

MODEL_IDS = {
    "mirror": "cf0fdebd-05d3-590e-b7f4-e0a86ca7a566",
    "muse": "1232aafd-84aa-5a11-8eb6-15560a00fcbb",
    "mind": "8766e73c-552a-5ee5-a5dc-cf45ade1a21f",
    "sense": "9101a19d-07d3-592e-8031-501089a16e7b",
    "world": "6378613c-79f7-59fa-a52b-d2c229a4611e",
}
MUSE_ID = MODEL_IDS["muse"]
MIRROR_ID = MODEL_IDS["mirror"]


async def _verified_profile(api_client: httpx.AsyncClient, stub_asr, email: str):
    headers, data = await register_user(api_client, email=email)
    profile = await create_profile(api_client, headers)
    await verify_profile_consent(api_client, headers, profile["id"])
    return headers, data, profile


async def _session(
    api_client: httpx.AsyncClient,
    headers: dict[str, str],
    profile_id: str,
    model_version_id=None,
    *,
    include_model_field: bool = True,
):
    body = {
        "persona_profile_id": profile_id,
        "interaction_mode": "voice_direct",
        "delivery_type": "turn_mp4",
        "locale": "zh-CN",
    }
    if include_model_field:
        body["model_version_id"] = model_version_id
    return await api_client.post("/api/v1/sessions", headers=headers, json=body)


async def test_models_series_slug_and_model_key_are_accurate(
    api_client: httpx.AsyncClient,
) -> None:
    response = await api_client.get("/api/v1/models")
    assert response.status_code == 200
    items = response.json()["data"]["items"]
    by_slug = {item["series_slug"]: item for item in items}
    assert set(by_slug) == {"mirror", "muse", "mind", "sense", "world"}
    for slug, item in by_slug.items():
        assert item["model_key"] == f"{slug}-rivus"
        assert item["version_tag"] == "0.1.0"
        assert item["status"] == "released"
        assert item["access_type"] == "free"
        assert item["can_use_now"] is True
        assert item["required_action"] == "none"
        assert item["is_ai_generated"] is True
        assert item["non_commercial_notice"]


async def test_default_and_explicit_muse_model_routing(
    api_client: httpx.AsyncClient,
    db_session,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    headers, data, profile = await _verified_profile(
        api_client, stub_asr, "m6-route@example.com"
    )

    # Omitted model_version_id -> defaults to Muse (backward compatible).
    default = await _session(api_client, headers, profile["id"], include_model_field=False)
    assert default.status_code == 201, default.text
    default_data = default.json()["data"]
    assert default_data["model_version_id"] == MUSE_ID
    assert default_data["worker_session_id"]

    # Explicit null -> same default.
    null_model = await _session(api_client, headers, profile["id"], None)
    assert null_model.status_code == 201
    assert null_model.json()["data"]["model_version_id"] == MUSE_ID

    # Explicit Muse id -> routed to Muse and echoed.
    explicit = await _session(api_client, headers, profile["id"], MUSE_ID)
    assert explicit.status_code == 201, explicit.text
    assert explicit.json()["data"]["model_version_id"] == MUSE_ID

    rows = (await db_session.scalars(select(Session))).all()
    assert len(rows) == 3
    assert all(row.model_version_id == MUSE_ID for row in rows)


async def test_mock_series_returns_503_model_unavailable_with_clear_message(
    api_client: httpx.AsyncClient, db_session, stub_asr: StubConsentAsr, fake_bridge
) -> None:
    headers, data, profile = await _verified_profile(
        api_client, stub_asr, "m6-mock@example.com"
    )
    bridge_calls_before = len(fake_bridge.created_sessions)

    for slug in ("mirror", "mind", "sense", "world"):
        response = await _session(api_client, headers, profile["id"], MODEL_IDS[slug])
        assert response.status_code == 503, (slug, response.text)
        body = response.json()
        assert body["code"] == "MODEL_UNAVAILABLE"
        assert "engine" in body["message"].lower() or "mock" in body["message"].lower()
        assert "internal server error" not in response.text.lower()

    # No session rows / no bridge calls for failed mock routing.
    assert await db_session.scalar(select(func.count()).select_from(Session)) == 0
    assert len(fake_bridge.created_sessions) == bridge_calls_before


async def test_authz_before_model_gates_and_mock_applies_to_admin(
    api_client: httpx.AsyncClient, db_session, stub_asr: StubConsentAsr
) -> None:
    # Check order: persona/consent authorization precedes model routing, so an
    # unverified profile gets CONSENT_NOT_VERIFIED even for a mock model.
    headers, reg = await register_user(api_client, email="m6-unverified@example.com")
    profile = await create_profile(api_client, headers)
    unverified = await _session(api_client, headers, profile["id"], MIRROR_ID)
    assert unverified.status_code == 403
    assert unverified.json()["code"] == "CONSENT_NOT_VERIFIED"

    # Admin also gets MODEL_UNAVAILABLE for a mock model (no engine exists).
    admin_headers, _ = await register_user(api_client, email="m6-admin@example.com")
    await promote_to_admin(db_session, "m6-admin@example.com")
    admin_profile = await create_profile(api_client, admin_headers)
    await verify_profile_consent(api_client, admin_headers, admin_profile["id"])
    admin_mock = await _session(api_client, admin_headers, admin_profile["id"], MIRROR_ID)
    assert admin_mock.status_code == 503
    assert admin_mock.json()["code"] == "MODEL_UNAVAILABLE"
    assert reg["user"]["role"] == "user"


async def test_unknown_offline_and_admin_preview_model_rules(
    api_client: httpx.AsyncClient, db_session, stub_asr: StubConsentAsr
) -> None:
    headers, _, profile = await _verified_profile(
        api_client, stub_asr, "m6-status@example.com"
    )

    unknown = await _session(api_client, headers, profile["id"], str(uuid.uuid4()))
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "MODEL_NOT_FOUND"

    muse = await db_session.get(ModelVersion, MUSE_ID)
    for status in ("draft", "internal", "maintenance", "archived"):
        muse.status = status
        await db_session.commit()
        resp = await _session(api_client, headers, profile["id"], MUSE_ID)
        assert resp.status_code == 403, (status, resp.text)
        assert resp.json()["code"] == "MODEL_NOT_AVAILABLE"

    # Canary consistency: non-admin cannot use canary directly and /models
    # reports can_use_now=false / required_action=coming_soon.
    muse.status = "canary"
    await db_session.commit()
    canary_session = await _session(api_client, headers, profile["id"], MUSE_ID)
    assert canary_session.status_code == 403
    assert canary_session.json()["code"] == "MODEL_NOT_AVAILABLE"
    models_resp = await api_client.get("/api/v1/models", headers=headers)
    canary_item = next(
        m for m in models_resp.json()["data"]["items"] if m["id"] == MUSE_ID
    )
    assert canary_item["status"] == "canary"
    assert canary_item["can_use_now"] is False
    assert canary_item["required_action"] == "coming_soon"

    # Admin preview: draft/canary Muse is allowed, archived rejected; mock still no engine.
    admin_headers, _ = await register_user(api_client, email="m6-admin2@example.com")
    await promote_to_admin(db_session, "m6-admin2@example.com")
    admin_profile = await create_profile(api_client, admin_headers)
    await verify_profile_consent(api_client, admin_headers, admin_profile["id"])
    admin_models = await api_client.get("/api/v1/models", headers=admin_headers)
    admin_canary = next(
        m for m in admin_models.json()["data"]["items"] if m["id"] == MUSE_ID
    )
    assert admin_canary["status"] == "canary"
    assert admin_canary["can_use_now"] is True
    admin_canary_session = await _session(
        api_client, admin_headers, admin_profile["id"], MUSE_ID
    )
    assert admin_canary_session.status_code == 201, admin_canary_session.text
    assert admin_canary_session.json()["data"]["model_version_id"] == MUSE_ID

    muse.status = "draft"
    await db_session.commit()
    admin_draft = await _session(api_client, admin_headers, admin_profile["id"], MUSE_ID)
    assert admin_draft.status_code == 201, admin_draft.text
    assert admin_draft.json()["data"]["model_version_id"] == MUSE_ID

    muse.status = "archived"
    await db_session.commit()
    admin_archived = await _session(api_client, admin_headers, admin_profile["id"], MUSE_ID)
    assert admin_archived.status_code == 403
    assert admin_archived.json()["code"] == "MODEL_NOT_AVAILABLE"


async def test_pass_invite_url_uses_public_web_base_url(
    api_client: httpx.AsyncClient, db_session
) -> None:
    admin_headers, _ = await register_user(api_client, email="m6-pass-admin@example.com")
    await promote_to_admin(db_session, "m6-pass-admin@example.com")
    created = await api_client.post(
        "/api/v1/admin/passes",
        headers=admin_headers,
        json={
            "batch_name": "M6 Invite URL",
            "ticket_type": "swell_pass",
            "scope_type": "unrestricted",
            "allowed_targets": [],
            "quantity": 1,
            "max_activations": 1,
            "duration_hours": 24,
        },
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]["passes"][0]
    assert data["invite_url"] == (
        f"https://sentiluna.linkling.cn/redeem?pass={data['pass_plain']}"
    )
