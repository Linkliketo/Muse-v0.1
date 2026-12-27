"""Persona profile CRUD, upload validation, media playback and IDOR tests."""

from __future__ import annotations

from pathlib import Path

import httpx

from sqlalchemy import func, select

from app.core.config import Settings
from app.models.entities import Session
from tests.conftest import StubConsentAsr
from tests.helpers import (
    JPG_BYTES,
    MP3_BYTES,
    OGG_BYTES,
    PNG_BYTES,
    WEBP_BYTES,
    WAV_BYTES,
    WEBM_BYTES,
    create_profile,
    profile_files,
    register_user,
    verify_profile_consent,
)


async def test_create_list_get_and_media_playback(
    api_client: httpx.AsyncClient, api_settings: Settings
) -> None:
    headers, auth_data = await register_user(api_client, email="owner@example.com")
    profile = await create_profile(api_client, headers, name="  My Persona  ")

    assert profile["name"] == "My Persona"
    assert profile["user_id"] == auth_data["user"]["id"]
    assert profile["is_voice_consent_verified"] is False
    assert profile["voice_consent_at"] is None
    assert profile["portrait_file_key"].startswith("persona_profiles/")
    assert profile["portrait_file_key"].endswith("_portrait.png")
    assert profile["ref_audio_file_key"].endswith("_ref_audio.wav")
    assert profile["portrait_url"].startswith("/api/v1/media/")
    assert profile["ref_audio_url"].startswith("/api/v1/media/")
    assert not Path(profile["portrait_file_key"]).is_absolute()

    # Files are stored under UPLOAD_DIR (outside repo in production).
    stored = api_settings.upload_dir / profile["portrait_file_key"]
    assert stored.read_bytes() == PNG_BYTES

    listed = await api_client.get("/api/v1/persona-profiles", headers=headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["data"]["items"]] == [profile["id"]]

    fetched = await api_client.get(
        f"/api/v1/persona-profiles/{profile['id']}", headers=headers
    )
    assert fetched.status_code == 200
    assert fetched.json()["data"]["portrait_url"] == profile["portrait_url"]

    # Full media playback with Authorization header
    media = await api_client.get(profile["portrait_url"], headers=headers)
    assert media.status_code == 200
    assert media.content == PNG_BYTES
    assert media.headers["content-type"] == "image/png"
    assert media.headers["accept-ranges"] == "bytes"

    # Query token works for <img>/<audio>/<video> elements
    media_query = await api_client.get(
        f"{profile['ref_audio_url']}?token={auth_data['access_token']}"
    )
    assert media_query.status_code == 200
    assert media_query.content == WAV_BYTES

    # HTTP Range returns 206 with the requested slice
    partial = await api_client.get(
        profile["portrait_url"], headers={**headers, "Range": "bytes=0-3"}
    )
    assert partial.status_code == 206
    assert partial.content == PNG_BYTES[:4]
    assert partial.headers["content-range"] == f"bytes 0-3/{len(PNG_BYTES)}"

    # Invalid range -> 416
    bad_range = await api_client.get(
        profile["portrait_url"], headers={**headers, "Range": "bytes=99999-"}
    )
    assert bad_range.status_code == 416


async def test_idor_profile_and_media_are_not_accessible_by_other_user(
    api_client: httpx.AsyncClient,
) -> None:
    alice_headers, _ = await register_user(api_client, email="alice2@example.com")
    bob_headers, _ = await register_user(api_client, email="bob2@example.com")
    profile = await create_profile(api_client, alice_headers)

    # Bob's list does not include Alice's profile
    bob_list = await api_client.get("/api/v1/persona-profiles", headers=bob_headers)
    assert bob_list.json()["data"]["items"] == []

    # Bob cannot GET / DELETE Alice's profile -> 404 (no existence leak)
    bob_get = await api_client.get(
        f"/api/v1/persona-profiles/{profile['id']}", headers=bob_headers
    )
    assert bob_get.status_code == 404
    assert bob_get.json()["code"] == "RESOURCE_NOT_FOUND"

    bob_delete = await api_client.delete(
        f"/api/v1/persona-profiles/{profile['id']}", headers=bob_headers
    )
    assert bob_delete.status_code == 404

    # Bob cannot play Alice's portrait or reference audio -> 404
    for url in (profile["portrait_url"], profile["ref_audio_url"]):
        bob_media = await api_client.get(url, headers=bob_headers)
        assert bob_media.status_code == 404

    # Alice can still access her profile
    still_there = await api_client.get(
        f"/api/v1/persona-profiles/{profile['id']}", headers=alice_headers
    )
    assert still_there.status_code == 200


async def test_delete_profile_cascades_database_and_files(
    api_client: httpx.AsyncClient, api_settings: Settings
) -> None:
    headers, _ = await register_user(api_client, email="deleter@example.com")
    profile = await create_profile(api_client, headers)
    portrait_path = api_settings.upload_dir / profile["portrait_file_key"]
    audio_path = api_settings.upload_dir / profile["ref_audio_file_key"]
    assert portrait_path.exists() and audio_path.exists()

    deleted = await api_client.delete(
        f"/api/v1/persona-profiles/{profile['id']}", headers=headers
    )
    assert deleted.status_code == 200
    assert deleted.json()["data"]["deleted"] is True

    assert not portrait_path.exists()
    assert not audio_path.exists()
    missing = await api_client.get(
        f"/api/v1/persona-profiles/{profile['id']}", headers=headers
    )
    assert missing.status_code == 404
    media_missing = await api_client.get(profile["portrait_url"], headers=headers)
    assert media_missing.status_code == 404


async def test_accepts_declared_image_and_audio_formats(api_client: httpx.AsyncClient) -> None:
    headers, _ = await register_user(api_client, email="formats@example.com")
    for portrait, expected_ext in ((JPG_BYTES, ".jpg"), (WEBP_BYTES, ".webp")):
        resp = await api_client.post(
            "/api/v1/persona-profiles",
            headers=headers,
            data={"name": "Format Test"},
            files=profile_files(portrait, MP3_BYTES),
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()["data"]
        assert data["portrait_file_key"].endswith(f"_portrait{expected_ext}")
        assert data["ref_audio_file_key"].endswith("_ref_audio.mp3")

    ogg_resp = await api_client.post(
        "/api/v1/persona-profiles",
        headers=headers,
        data={"name": "OGG"},
        files=profile_files(PNG_BYTES, OGG_BYTES),
    )
    assert ogg_resp.status_code == 201
    assert ogg_resp.json()["data"]["ref_audio_file_key"].endswith("_ref_audio.ogg")


async def test_rejects_fake_mime_and_unsupported_types(api_client: httpx.AsyncClient) -> None:
    headers, _ = await register_user(api_client, email="badfile@example.com")

    fake_portrait = await api_client.post(
        "/api/v1/persona-profiles",
        headers=headers,
        data={"name": "Fake"},
        files={
            "portrait_file": ("evil.png", b"not an image", "image/png"),
            "ref_audio_file": ("ok.wav", WAV_BYTES, "audio/wav"),
        },
    )
    assert fake_portrait.status_code == 400
    assert fake_portrait.json()["code"] == "FILE_INVALID_TYPE"

    fake_audio = await api_client.post(
        "/api/v1/persona-profiles",
        headers=headers,
        data={"name": "Fake audio"},
        files={
            "portrait_file": ("ok.png", PNG_BYTES, "image/png"),
            "ref_audio_file": ("evil.wav", b"not audio", "audio/wav"),
        },
    )
    assert fake_audio.status_code == 400
    assert fake_audio.json()["code"] == "FILE_INVALID_TYPE"

    # WebM is allowed for consent verification but not for ref_audio_file upload
    webm_audio = await api_client.post(
        "/api/v1/persona-profiles",
        headers=headers,
        data={"name": "WebM"},
        files=profile_files(PNG_BYTES, WEBM_BYTES),
    )
    assert webm_audio.status_code == 400
    assert webm_audio.json()["code"] == "FILE_INVALID_TYPE"

    # No files persisted for rejected requests
    listed = await api_client.get("/api/v1/persona-profiles", headers=headers)
    assert listed.json()["data"]["items"] == []


async def test_rejects_oversized_upload(
    api_client: httpx.AsyncClient, api_settings: Settings
) -> None:
    headers, _ = await register_user(api_client, email="bigfile@example.com")
    too_big = PNG_BYTES + b"\x00" * (api_settings.max_upload_size_mb * 1024 * 1024)
    response = await api_client.post(
        "/api/v1/persona-profiles",
        headers=headers,
        data={"name": "Too Big"},
        files=profile_files(too_big, WAV_BYTES),
    )
    assert response.status_code == 413
    assert response.json()["code"] == "FILE_TOO_LARGE"


async def test_blank_name_rejected(api_client: httpx.AsyncClient) -> None:
    headers, _ = await register_user(api_client, email="blank@example.com")
    response = await api_client.post(
        "/api/v1/persona-profiles",
        headers=headers,
        data={"name": "   "},
        files=profile_files(),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


async def test_profile_endpoints_require_auth(api_client: httpx.AsyncClient) -> None:
    response = await api_client.get("/api/v1/persona-profiles")
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_REQUIRED"
    media = await api_client.get("/api/v1/media/00000000-0000-4000-8000-000000000000/play")
    assert media.status_code == 401


async def test_delete_profile_with_dependent_session_deletes_session_and_files(
    api_client: httpx.AsyncClient,
    api_settings: Settings,
    db_session,
    stub_asr: StubConsentAsr,
) -> None:
    headers, _ = await register_user(api_client, email="sessiondel@example.com")
    profile = await create_profile(api_client, headers)
    await verify_profile_consent(api_client, headers, profile["id"])
    session_resp = await api_client.post(
        "/api/v1/sessions",
        headers=headers,
        json={
            "persona_profile_id": profile["id"],
            "interaction_mode": "voice_direct",
            "delivery_type": "turn_mp4",
        },
    )
    assert session_resp.status_code == 201
    session_id = session_resp.json()["data"]["id"]

    # Regression for P1: FK RESTRICT on sessions used to raise 500.
    deleted = await api_client.delete(
        f"/api/v1/persona-profiles/{profile['id']}", headers=headers
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["data"]["deleted"] is True
    assert not (api_settings.upload_dir / profile["portrait_file_key"]).exists()

    remaining = await db_session.scalar(
        select(func.count()).select_from(Session).where(Session.persona_profile_id == profile["id"])
    )
    assert remaining == 0
    assert await db_session.get(Session, session_id) is None
