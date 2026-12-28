"""M2 turn-mp4 chain tests with an in-memory bridge stub."""

from __future__ import annotations

import uuid
from datetime import timedelta

import httpx
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.time import utcnow
from app.models.entities import (
    MediaAsset,
    ModelVersion,
    QuotaUsageDaily,
    Session,
)
from tests.conftest import StubConsentAsr
from tests.helpers import (
    PNG_BYTES,
    WAV_BYTES,
    WEBM_BYTES,
    FakeModelBridgeClient,
    create_profile,
    register_user,
    verify_profile_consent,
)

MODEL_ID = "1232aafd-84aa-5a11-8eb6-15560a00fcbb"


async def _verified_setup(api_client: httpx.AsyncClient, stub_asr, email: str):
    headers, data = await register_user(api_client, email=email)
    profile = await create_profile(api_client, headers)
    await verify_profile_consent(api_client, headers, profile["id"])
    return headers, data, profile


async def _create_mp4_session(api_client, headers, profile_id, delivery="turn_mp4"):
    return await api_client.post(
        "/api/v1/sessions",
        headers=headers,
        json={
            "persona_profile_id": profile_id,
            "interaction_mode": "voice_direct",
            "delivery_type": delivery,
            "locale": "zh-CN",
        },
    )


async def _turn(client, headers, session_id, audio=WAV_BYTES, filename="chat.wav", ctype="audio/wav"):
    return await client.post(
        f"/api/v1/sessions/{session_id}/turn-mp4",
        headers=headers,
        files={"audio_file": (filename, audio, ctype)},
    )


async def test_turn_mp4_full_chain_stores_media_and_settles_usage(
    api_client: httpx.AsyncClient,
    api_settings: Settings,
    db_session,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    headers, data, profile = await _verified_setup(
        api_client, stub_asr, "turn-ok@example.com"
    )
    created = await _create_mp4_session(api_client, headers, profile["id"])
    assert created.status_code == 201, created.text
    session_data = created.json()["data"]
    session_id = session_data["id"]
    worker_id = session_data["worker_session_id"]
    assert isinstance(worker_id, str) and worker_id

    # Bridge create_session received the persona files from UPLOAD_DIR.
    assert len(fake_bridge.created_sessions) == 1
    call = fake_bridge.created_sessions[0]
    assert call["session_id"] == session_id
    assert call["persona_profile_id"] == profile["id"]
    assert call["locale"] == "zh-CN"
    assert call["portrait_bytes"] == PNG_BYTES
    assert call["portrait_mime"] == "image/png"
    assert call["ref_audio_bytes"] == WAV_BYTES
    assert call["ref_audio_mime"] == "audio/wav"

    response = await _turn(api_client, headers, session_id)
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["code"] == "OK"
    data_out = payload["data"]
    turn_id = data_out["turn_id"]
    assert uuid.UUID(turn_id)
    assert data_out["reply_text"] == fake_bridge.reply_text
    assert data_out["duration_ms"] == 1500
    assert data_out["audio_url"].startswith("/api/v1/media/")
    assert data_out["video_mp4_url"].startswith("/api/v1/media/")
    assert data_out["is_ai_generated"] is True
    assert data_out["non_commercial_notice"]

    assert len(fake_bridge.turn_calls) == 1
    turn_call = fake_bridge.turn_calls[0]
    assert turn_call["worker_session_id"] == worker_id
    assert turn_call["audio_bytes"] == WAV_BYTES
    assert turn_call["turn_id"] == turn_id

    # Files stored under OUTPUT_DIR (keys prefixed outputs/).
    audio_file = api_settings.output_dir / f"sessions/{session_id}/turns/{turn_id}/audio.wav"
    video_file = api_settings.output_dir / f"sessions/{session_id}/turns/{turn_id}/video.mp4"
    assert audio_file.read_bytes() == fake_bridge.audio_bytes
    assert video_file.read_bytes() == fake_bridge.video_bytes

    # Media assets persisted with AI headers and playable via owner-checked URL.
    assets = (await db_session.scalars(select(MediaAsset))).all()
    turn_assets = [a for a in assets if a.asset_type in ("turn_audio", "turn_video")]
    assert len(turn_assets) == 2
    assert {a.asset_type for a in turn_assets} == {"turn_audio", "turn_video"}
    audio_resp = await api_client.get(data_out["audio_url"], headers=headers)
    assert audio_resp.status_code == 200
    assert audio_resp.content == fake_bridge.audio_bytes
    assert audio_resp.headers["content-type"] == "audio/wav"
    assert audio_resp.headers.get("x-ai-generated") == "true"
    video_resp = await api_client.get(data_out["video_mp4_url"], headers=headers)
    assert video_resp.status_code == 200
    assert video_resp.content == fake_bridge.video_bytes
    assert video_resp.headers["content-type"] == "video/mp4"

    # Usage settled: 1 turn, ceil(1500ms / 1000) = 2 video seconds.
    summary = await api_client.get("/api/v1/account/summary", headers=headers)
    usage = summary.json()["data"]["usage_today"]
    assert usage["turns_used"] == 1
    assert usage["video_seconds_used"] == 2
    usage_row = await db_session.scalar(
        select(QuotaUsageDaily).where(QuotaUsageDaily.user_id == data["user"]["id"])
    )
    assert usage_row is not None and usage_row.turns_used == 1

    # WebM chat audio is accepted too.
    second = await _turn(
        api_client, headers, session_id, WEBM_BYTES, "chat.webm", "audio/webm"
    )
    assert second.status_code == 200, second.text
    assert second.json()["data"]["turn_id"] != turn_id


async def test_turn_mp4_ownership_and_input_validation(
    api_client: httpx.AsyncClient,
    api_settings: Settings,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    alice_headers, _, profile = await _verified_setup(api_client, stub_asr, "turn-alice@example.com")
    bob_headers, _ = await register_user(api_client, email="turn-bob@example.com")
    session = await _create_mp4_session(api_client, alice_headers, profile["id"])
    assert session.status_code == 201
    session_id = session.json()["data"]["id"]

    # Non-owner cannot use Alice's session (404) and cannot play her media.
    bob_turn = await _turn(api_client, bob_headers, session_id)
    assert bob_turn.status_code == 404
    assert bob_turn.json()["code"] == "RESOURCE_NOT_FOUND"
    ok = await _turn(api_client, alice_headers, session_id)
    assert ok.status_code == 200
    bob_media = await api_client.get(ok.json()["data"]["video_mp4_url"], headers=bob_headers)
    assert bob_media.status_code == 404

    # Unauthenticated -> 401.
    unauth = await api_client.post(
        f"/api/v1/sessions/{session_id}/turn-mp4",
        files={"audio_file": ("a.wav", WAV_BYTES, "audio/wav")},
    )
    assert unauth.status_code == 401
    assert unauth.json()["code"] == "AUTH_REQUIRED"

    # Realtime session rejects turn-mp4.
    rt = await _create_mp4_session(api_client, alice_headers, profile["id"], "realtime_stream")
    assert rt.status_code == 201
    rt_id = rt.json()["data"]["id"]
    wrong_delivery = await _turn(api_client, alice_headers, rt_id)
    assert wrong_delivery.status_code == 400
    assert wrong_delivery.json()["code"] == "MODEL_UNSUPPORTED_MODE"

    # Invalid audio type -> 400; oversize -> 413.
    bad_audio = await _turn(
        api_client, alice_headers, session_id, b"not-audio", "a.wav", "audio/wav"
    )
    assert bad_audio.status_code == 400
    assert bad_audio.json()["code"] == "FILE_INVALID_TYPE"
    huge = WAV_BYTES + b"\x00" * (api_settings.max_upload_size_mb * 1024 * 1024)
    too_big = await _turn(api_client, alice_headers, session_id, huge)
    assert too_big.status_code == 413
    assert too_big.json()["code"] == "FILE_TOO_LARGE"

    # Unknown session id -> 404.
    missing = await _turn(api_client, alice_headers, str(uuid.uuid4()))
    assert missing.status_code == 404


async def test_turn_mp4_bridge_failures_are_graceful_and_leave_no_side_effects(
    api_client: httpx.AsyncClient,
    api_settings: Settings,
    db_session,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    headers, data, profile = await _verified_setup(
        api_client, stub_asr, "turn-fail@example.com"
    )

    # Bridge unavailable during session creation -> 503 MODEL_UNAVAILABLE, no session row.
    fake_bridge.fail_create = True
    failed_create = await _create_mp4_session(api_client, headers, profile["id"])
    assert failed_create.status_code == 503
    assert failed_create.json()["code"] == "MODEL_UNAVAILABLE"
    assert await db_session.scalar(select(func.count()).select_from(Session)) == 0

    # Bridge unavailable during turn -> 503, no assets/files/quota/usage.
    fake_bridge.fail_create = False
    created = await _create_mp4_session(api_client, headers, profile["id"])
    assert created.status_code == 201
    session_id = created.json()["data"]["id"]
    fake_bridge.fail_turn = True
    failed_turn = await _turn(api_client, headers, session_id)
    assert failed_turn.status_code == 503
    assert failed_turn.json()["code"] == "MODEL_UNAVAILABLE"
    assets = await db_session.scalar(
        select(func.count())
        .select_from(MediaAsset)
        .where(MediaAsset.asset_type.in_(("turn_audio", "turn_video")))
    )
    assert assets == 0
    turns_dir = api_settings.output_dir / "sessions" / session_id
    assert not turns_dir.exists() or not any(turns_dir.rglob("*"))
    usage_row = await db_session.scalar(
        select(QuotaUsageDaily).where(QuotaUsageDaily.user_id == data["user"]["id"])
    )
    assert usage_row is None

    # Retry succeeds and settles usage once.
    fake_bridge.fail_turn = False
    ok = await _turn(api_client, headers, session_id)
    assert ok.status_code == 200
    summary = await api_client.get("/api/v1/account/summary", headers=headers)
    assert summary.json()["data"]["usage_today"]["turns_used"] == 1


async def test_turn_mp4_lazy_worker_session_and_permission_rechecks(
    api_client: httpx.AsyncClient,
    db_session,
    stub_asr: StubConsentAsr,
    fake_bridge: FakeModelBridgeClient,
) -> None:
    headers, data, profile = await _verified_setup(
        api_client, stub_asr, "turn-recheck@example.com"
    )
    model = await db_session.get(ModelVersion, MODEL_ID)
    model.free_user_quota = {
        "daily_turns": 1,
        "daily_video_seconds": 30,
        "max_concurrency": 1,
    }
    await db_session.commit()

    created = await _create_mp4_session(api_client, headers, profile["id"])
    assert created.status_code == 201
    session_id = created.json()["data"]["id"]

    # Simulate a legacy session without worker_session_id -> lazily created on turn.
    session_row = await db_session.get(Session, session_id)
    session_row.worker_session_id = None
    await db_session.commit()
    lazy = await _turn(api_client, headers, session_id)
    assert lazy.status_code == 200, lazy.text
    assert len(fake_bridge.created_sessions) == 2
    await db_session.refresh(session_row)
    assert session_row.worker_session_id

    # Quota exhausted -> 429, bridge not called.
    calls_before = len(fake_bridge.turn_calls)
    today = utcnow().date()
    usage = await db_session.scalar(
        select(QuotaUsageDaily).where(
            QuotaUsageDaily.user_id == data["user"]["id"],
            QuotaUsageDaily.usage_date == today,
        )
    )
    usage.turns_used = 1
    await db_session.commit()
    quota_blocked = await _turn(api_client, headers, session_id)
    assert quota_blocked.status_code == 429
    assert quota_blocked.json()["code"] == "QUOTA_EXCEEDED"
    assert len(fake_bridge.turn_calls) == calls_before

    # Maintenance status -> 403 MODEL_NOT_AVAILABLE, bridge not called.
    usage.turns_used = 0
    model.status = "maintenance"
    await db_session.commit()
    maintenance = await _turn(api_client, headers, session_id)
    assert maintenance.status_code == 403
    assert maintenance.json()["code"] == "MODEL_NOT_AVAILABLE"
    assert len(fake_bridge.turn_calls) == calls_before

    # Consent revoked after session creation -> 403 CONSENT_NOT_VERIFIED.
    model.status = "released"
    from app.models.entities import PersonaProfile

    profile_row = await db_session.get(PersonaProfile, profile["id"])
    profile_row.is_voice_consent_verified = False
    await db_session.commit()
    consent_blocked = await _turn(api_client, headers, session_id)
    assert consent_blocked.status_code == 403
    assert consent_blocked.json()["code"] == "CONSENT_NOT_VERIFIED"
    assert len(fake_bridge.turn_calls) == calls_before
