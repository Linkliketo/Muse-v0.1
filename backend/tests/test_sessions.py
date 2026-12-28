"""POST /api/v1/sessions permission gate tests (M1 minimal version)."""

from __future__ import annotations

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import ModelVersion
from tests.conftest import StubConsentAsr
from tests.helpers import create_profile, register_user, verify_profile_consent


async def _session_body(profile_id: str, **overrides) -> dict:
    body = {
        "persona_profile_id": profile_id,
        "interaction_mode": "voice_direct",
        "delivery_type": "realtime_stream",
        "locale": "zh-CN",
    }
    body.update(overrides)
    return body


async def test_unverified_profile_is_rejected_with_consent_not_verified(
    api_client: httpx.AsyncClient,
) -> None:
    headers, _ = await register_user(api_client, email="gate1@example.com")
    profile = await create_profile(api_client, headers)

    response = await api_client.post(
        "/api/v1/sessions", headers=headers, json=await _session_body(profile["id"])
    )
    assert response.status_code == 403
    assert response.json()["code"] == "CONSENT_NOT_VERIFIED"


async def test_verified_profile_can_create_realtime_and_turn_mp4_sessions(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr
) -> None:
    headers, _ = await register_user(api_client, email="gate2@example.com")
    profile = await create_profile(api_client, headers)
    await verify_profile_consent(api_client, headers, profile["id"])

    realtime = await api_client.post(
        "/api/v1/sessions", headers=headers, json=await _session_body(profile["id"])
    )
    assert realtime.status_code == 201, realtime.text
    data = realtime.json()["data"]
    assert data["status"] == "created"
    assert data["interaction_mode"] == "voice_direct"
    assert data["delivery_type"] == "realtime_stream"
    assert data["persona_profile_id"] == profile["id"]
    assert data["locale"] == "zh-CN"
    assert isinstance(data["worker_session_id"], str) and data["worker_session_id"]
    assert data["ws_path"] == f"/ws/v1/sessions/{data['id']}"
    assert data["created_at"]

    mp4 = await api_client.post(
        "/api/v1/sessions",
        headers=headers,
        json=await _session_body(profile["id"], delivery_type="turn_mp4"),
    )
    assert mp4.status_code == 201
    mp4_data = mp4.json()["data"]
    assert mp4_data["delivery_type"] == "turn_mp4"
    assert mp4_data["ws_path"] is None
    assert mp4_data["id"] != data["id"]


async def test_cascade_mode_is_rejected_as_unsupported(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr
) -> None:
    headers, _ = await register_user(api_client, email="gate3@example.com")
    profile = await create_profile(api_client, headers)
    await verify_profile_consent(api_client, headers, profile["id"])

    response = await api_client.post(
        "/api/v1/sessions",
        headers=headers,
        json=await _session_body(profile["id"], interaction_mode="cascade"),
    )
    assert response.status_code == 400
    assert response.json()["code"] == "MODEL_UNSUPPORTED_MODE"


async def test_other_users_profile_cannot_be_used(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr
) -> None:
    alice_headers, _ = await register_user(api_client, email="alice4@example.com")
    bob_headers, _ = await register_user(api_client, email="bob4@example.com")
    profile = await create_profile(api_client, alice_headers)
    await verify_profile_consent(api_client, alice_headers, profile["id"])

    response = await api_client.post(
        "/api/v1/sessions", headers=bob_headers, json=await _session_body(profile["id"])
    )
    assert response.status_code == 404
    assert response.json()["code"] == "RESOURCE_NOT_FOUND"


async def test_pass_required_and_maintenance_models_block_sessions(
    api_client: httpx.AsyncClient,
    db_session: AsyncSession,
    stub_asr: StubConsentAsr,
) -> None:
    headers, _ = await register_user(api_client, email="gate5@example.com")
    profile = await create_profile(api_client, headers)
    await verify_profile_consent(api_client, headers, profile["id"])

    model = await db_session.get(ModelVersion, "1232aafd-84aa-5a11-8eb6-15560a00fcbb")
    model.access_type = "pass_required"
    await db_session.commit()
    pass_required = await api_client.post(
        "/api/v1/sessions", headers=headers, json=await _session_body(profile["id"])
    )
    assert pass_required.status_code == 403
    assert pass_required.json()["code"] == "PASS_REQUIRED"

    model.access_type = "free"
    model.status = "maintenance"
    await db_session.commit()
    maintenance = await api_client.post(
        "/api/v1/sessions", headers=headers, json=await _session_body(profile["id"])
    )
    assert maintenance.status_code == 403
    assert maintenance.json()["code"] == "MODEL_NOT_AVAILABLE"


async def test_session_requires_auth_and_valid_payload(api_client: httpx.AsyncClient) -> None:
    unauth = await api_client.post(
        "/api/v1/sessions",
        json={
            "persona_profile_id": "00000000-0000-4000-8000-000000000000",
            "interaction_mode": "voice_direct",
            "delivery_type": "realtime_stream",
        },
    )
    assert unauth.status_code == 401
    assert unauth.json()["code"] == "AUTH_REQUIRED"

    headers, _ = await register_user(api_client, email="gate6@example.com")
    profile = await create_profile(api_client, headers)
    bad = await api_client.post(
        "/api/v1/sessions",
        headers=headers,
        json=await _session_body(profile["id"], delivery_type="websocket"),
    )
    assert bad.status_code == 422
    assert bad.json()["code"] == "VALIDATION_ERROR"


async def test_sessions_returns_503_model_unavailable_when_no_routable_model(
    api_client: httpx.AsyncClient,
    db_session: AsyncSession,
    stub_asr: StubConsentAsr,
) -> None:
    headers, _ = await register_user(api_client, email="gate7@example.com")
    profile = await create_profile(api_client, headers)
    await verify_profile_consent(api_client, headers, profile["id"])
    models = (await db_session.scalars(select(ModelVersion))).all()
    for model in models:
        model.status = "archived"
    await db_session.commit()

    response = await api_client.post(
        "/api/v1/sessions", headers=headers, json=await _session_body(profile["id"])
    )
    assert response.status_code == 503
    assert response.json()["code"] == "MODEL_UNAVAILABLE"
