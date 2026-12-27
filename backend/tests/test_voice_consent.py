"""Voice consent flow tests with a stub ASR (no real model dependency)."""

from __future__ import annotations

import re

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.models.entities import VoiceConsentChallenge
from app.services.consent_service import generate_challenge
from tests.conftest import StubConsentAsr
from tests.helpers import (
    WAV_BYTES,
    WEBM_BYTES,
    create_profile,
    register_user,
    verify_profile_consent,
)


async def _start(client: httpx.AsyncClient, headers: dict[str, str], profile_id: str) -> dict:
    response = await client.post(
        f"/api/v1/persona-profiles/{profile_id}/voice-consent/start", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def _verify(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    profile_id: str,
    challenge_id: str,
    audio: bytes = WAV_BYTES,
    filename: str = "reading.wav",
    content_type: str = "audio/wav",
) -> httpx.Response:
    return await client.post(
        f"/api/v1/persona-profiles/{profile_id}/voice-consent/verify",
        headers=headers,
        data={"challenge_id": challenge_id},
        files={"audio_file": (filename, audio, content_type)},
    )


async def test_full_consent_flow_marks_profile_verified(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr
) -> None:
    headers, _ = await register_user(api_client, email="consent@example.com")
    profile = await create_profile(api_client, headers)

    start = await _start(api_client, headers, profile["id"])
    assert re.search(r"\d{4}", start["challenge_text"])
    assert start["challenge_id"]
    assert start["expires_at"]

    verify = await _verify(api_client, headers, profile["id"], start["challenge_id"])
    assert verify.status_code == 200, verify.text
    data = verify.json()["data"]
    assert data["is_voice_consent_verified"] is True
    assert data["voice_consent_at"]
    assert data["match_score"] >= 0.8

    # Stub received the exact challenge text and audio
    assert len(stub_asr.calls) == 1
    assert stub_asr.calls[0]["challenge_text"] == start["challenge_text"]
    assert stub_asr.calls[0]["audio_len"] == len(WAV_BYTES)

    # Profile now reflects verified state
    fetched = await api_client.get(
        f"/api/v1/persona-profiles/{profile['id']}", headers=headers
    )
    assert fetched.json()["data"]["is_voice_consent_verified"] is True
    assert fetched.json()["data"]["voice_consent_at"]

    # Challenge is single-use
    reuse = await _verify(api_client, headers, profile["id"], start["challenge_id"])
    assert reuse.status_code == 400
    assert reuse.json()["code"] == "CONSENT_CHALLENGE_INVALID"


async def test_wrong_transcript_fails_without_verifying_profile(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr
) -> None:
    headers, _ = await register_user(api_client, email="wrong@example.com")
    profile = await create_profile(api_client, headers)
    start = await _start(api_client, headers, profile["id"])

    stub_asr.transcript = "今天天气不错，随便说点什么"
    failed = await _verify(api_client, headers, profile["id"], start["challenge_id"])
    assert failed.status_code == 422
    assert failed.json()["code"] == "CONSENT_VERIFICATION_FAILED"

    fetched = await api_client.get(
        f"/api/v1/persona-profiles/{profile['id']}", headers=headers
    )
    assert fetched.json()["data"]["is_voice_consent_verified"] is False

    # Same challenge can be retried while still pending, then succeeds
    stub_asr.transcript = start["challenge_text"]
    ok = await _verify(api_client, headers, profile["id"], start["challenge_id"])
    assert ok.status_code == 200
    assert ok.json()["data"]["is_voice_consent_verified"] is True


async def test_wrong_digits_fails_even_if_text_similarity_high(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr
) -> None:
    headers, _ = await register_user(api_client, email="digits@example.com")
    profile = await create_profile(api_client, headers)
    start = await _start(api_client, headers, profile["id"])
    digits = re.search(r"\d{4}", start["challenge_text"]).group(0)
    wrong_digits = "0000" if digits != "0000" else "1111"
    stub_asr.transcript = start["challenge_text"].replace(digits, wrong_digits)

    failed = await _verify(api_client, headers, profile["id"], start["challenge_id"])
    assert failed.status_code == 422
    assert failed.json()["code"] == "CONSENT_VERIFICATION_FAILED"


async def test_max_failed_attempts_invalidates_challenge(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr, api_settings: Settings
) -> None:
    headers, _ = await register_user(api_client, email="attempts@example.com")
    profile = await create_profile(api_client, headers)
    start = await _start(api_client, headers, profile["id"])
    stub_asr.transcript = "完全无关"

    for _ in range(api_settings.voice_consent_max_attempts):
        response = await _verify(api_client, headers, profile["id"], start["challenge_id"])
        assert response.status_code == 422

    # Challenge is now failed -> CONSENT_CHALLENGE_INVALID even with correct transcript
    stub_asr.transcript = start["challenge_text"]
    after = await _verify(api_client, headers, profile["id"], start["challenge_id"])
    assert after.status_code == 400
    assert after.json()["code"] == "CONSENT_CHALLENGE_INVALID"


async def test_expired_challenge_is_rejected(
    api_client: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    headers, _ = await register_user(api_client, email="expired@example.com")
    profile = await create_profile(api_client, headers)
    start = await _start(api_client, headers, profile["id"])

    challenge = await db_session.get(VoiceConsentChallenge, start["challenge_id"])
    challenge.expires_at = challenge.created_at.replace(year=2000)
    await db_session.commit()

    response = await _verify(api_client, headers, profile["id"], start["challenge_id"])
    assert response.status_code == 400
    assert response.json()["code"] == "CONSENT_CHALLENGE_INVALID"


async def test_consent_endpoints_enforce_ownership_and_input_validation(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr
) -> None:
    alice_headers, _ = await register_user(api_client, email="alice3@example.com")
    bob_headers, _ = await register_user(api_client, email="bob3@example.com")
    profile = await create_profile(api_client, alice_headers)
    start = await _start(api_client, alice_headers, profile["id"])

    # Bob cannot start or verify on Alice's profile -> 404
    bob_start = await api_client.post(
        f"/api/v1/persona-profiles/{profile['id']}/voice-consent/start",
        headers=bob_headers,
    )
    assert bob_start.status_code == 404
    bob_verify = await _verify(api_client, bob_headers, profile["id"], start["challenge_id"])
    assert bob_verify.status_code == 404

    # Malformed challenge id -> 400 CONSENT_CHALLENGE_INVALID
    bad_id = await _verify(api_client, alice_headers, profile["id"], "not-a-uuid")
    assert bad_id.status_code == 400
    assert bad_id.json()["code"] == "CONSENT_CHALLENGE_INVALID"

    # Invalid audio type -> 400 FILE_INVALID_TYPE
    bad_audio = await _verify(
        api_client,
        alice_headers,
        profile["id"],
        start["challenge_id"],
        audio=b"not-audio",
        filename="x.wav",
    )
    assert bad_audio.status_code == 400
    assert bad_audio.json()["code"] == "FILE_INVALID_TYPE"

    # WebM consent recording is accepted
    webm_ok = await _verify(
        api_client,
        alice_headers,
        profile["id"],
        start["challenge_id"],
        audio=WEBM_BYTES,
        filename="reading.webm",
        content_type="audio/webm",
    )
    assert webm_ok.status_code == 200


async def test_asr_unavailable_returns_503_and_keeps_challenge_usable(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr
) -> None:
    headers, _ = await register_user(api_client, email="asrdown@example.com")
    profile = await create_profile(api_client, headers)
    start = await _start(api_client, headers, profile["id"])

    stub_asr.error = AppError(503, ErrorCode.MODEL_UNAVAILABLE, "ASR down")
    down = await _verify(api_client, headers, profile["id"], start["challenge_id"])
    assert down.status_code == 503
    assert down.json()["code"] == "MODEL_UNAVAILABLE"

    stub_asr.error = None
    stub_asr.transcript = start["challenge_text"]
    ok = await _verify(api_client, headers, profile["id"], start["challenge_id"])
    assert ok.status_code == 200


async def test_start_invalidates_previous_pending_challenge(
    api_client: httpx.AsyncClient, stub_asr: StubConsentAsr
) -> None:
    headers, _ = await register_user(api_client, email="restart@example.com")
    profile = await create_profile(api_client, headers)
    first = await _start(api_client, headers, profile["id"])
    second = await _start(api_client, headers, profile["id"])
    assert first["challenge_id"] != second["challenge_id"]

    old = await _verify(api_client, headers, profile["id"], first["challenge_id"])
    assert old.status_code == 400
    ok = await _verify(api_client, headers, profile["id"], second["challenge_id"])
    assert ok.status_code == 200


@pytest.mark.parametrize("missing_field", ["challenge_id", "audio_file"])
async def test_verify_requires_multipart_fields(
    api_client: httpx.AsyncClient, missing_field: str
) -> None:
    headers, _ = await register_user(api_client, email=f"missing-{missing_field}@example.com")
    profile = await create_profile(api_client, headers)
    data = {} if missing_field == "challenge_id" else {"challenge_id": "x"}
    files = None if missing_field == "audio_file" else {"audio_file": ("a.wav", WAV_BYTES, "audio/wav")}
    response = await api_client.post(
        f"/api/v1/persona-profiles/{profile['id']}/voice-consent/verify",
        headers=headers,
        data=data,
        files=files,
    )
    assert response.status_code == 422



def test_challenge_code_is_always_four_digits_without_leading_zero() -> None:
    for _ in range(300):
        text, code = generate_challenge()
        assert re.fullmatch(r"[1-9]\d{3}", code), code
        assert code in text


async def test_consent_asr_client_ignores_environment_proxy() -> None:
    """Local bridge calls must not be routed through HTTP_PROXY."""
    import httpx

    from app.services.consent_asr import HttpConsentAsrClient

    client = HttpConsentAsrClient("http://127.0.0.1:18091", 5)
    try:
        assert isinstance(client._client, httpx.AsyncClient)
        assert client._client._trust_env is False
    finally:
        await client.aclose()


async def test_non_owner_invalid_audio_still_returns_404(
    api_client: httpx.AsyncClient,
) -> None:
    alice_headers, _ = await register_user(api_client, email="alice-own@example.com")
    bob_headers, _ = await register_user(api_client, email="bob-own@example.com")
    profile = await create_profile(api_client, alice_headers)
    start = await _start(api_client, alice_headers, profile["id"])

    # P2-1: ownership check happens before reading/validating uploaded audio.
    response = await _verify(
        api_client,
        bob_headers,
        profile["id"],
        start["challenge_id"],
        audio=b"not-audio",
        filename="x.wav",
    )
    assert response.status_code == 404
    assert response.json()["code"] == "RESOURCE_NOT_FOUND"
