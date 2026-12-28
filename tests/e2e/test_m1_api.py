"""M1 cross-module E2E tests against the live backend (API isolation & gates).

Covers:
- auth register/me/invalid token
- GET /models contract fields (v0.1.0 frozen)
- persona profile upload magic-byte validation, media playback + Range + ?token=
- IDOR isolation (user A vs user B: profile / media / consent / session)
- CONSENT_NOT_VERIFIED gate and cascade rejection (MODEL_UNSUPPORTED_MODE)
- real consent flow (SAPI TTS -> backend -> ASR 18091) + single-use challenge
- session creation (realtime_stream / turn_mp4) contract fields
- delete persona profile after session exists (regression for FK RESTRICT 500)
"""
from __future__ import annotations

import re

import httpx
import pytest

from conftest import (
    PNG_BYTES,
    E2eUser,
    create_profile,
    require_session_created_or_skip,
    silent_wav_bytes,
)

MODEL_SUMMARY_REQUIRED = {
    "id",
    "model_key",
    "version_tag",
    "series_slug",
    "display_name_zh",
    "display_name_en",
    "status",
    "access_type",
    "is_guest_allowed",
    "is_download_allowed",
    "is_mock",
    "interaction_mode",
    "delivery_types",
    "input_modalities",
    "output_modalities",
    "can_use_now",
    "required_action",
}


def test_health_and_models_contract(http: httpx.Client) -> None:
    health = http.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["code"] == "OK" and body["trace_id"]
    assert body["data"]["version"]
    assert set(body["data"]) >= {"status", "version", "db", "redis"}
    raw_health = health.text.lower()
    assert "mysql://" not in raw_health and "redis://" not in raw_health

    models = http.get("/models")
    assert models.status_code == 200, models.text
    envelope = models.json()
    assert envelope["code"] == "OK"
    items = envelope["data"]["items"]
    assert isinstance(items, list) and items
    muse = next(item for item in items if item["model_key"] == "muse-rivus")
    missing = MODEL_SUMMARY_REQUIRED - set(muse)
    assert not missing, f"ModelSummary missing keys: {missing}"
    assert muse["interaction_mode"] == "voice_direct"
    assert set(muse["delivery_types"]) == {"realtime_stream", "turn_mp4"}
    assert muse["access_type"] in {"free", "pass_required"}
    assert muse["is_download_allowed"] is False
    assert muse["output_video_mode"] in {"2d_video", None}
    assert muse["render_mode"] == "video_mp4"
    raw = models.text.lower()
    for forbidden in ("cteg", "flame", "avatar_params", "param_stream", "3d_render"):
        assert forbidden not in raw


def test_auth_me_and_invalid_tokens(http: httpx.Client, user_a: E2eUser) -> None:
    me = http.get("/me", headers=user_a.headers)
    assert me.status_code == 200
    assert me.json()["data"]["email"] == user_a.email
    assert me.json()["data"]["role"] == "user"

    missing = http.get("/me")
    assert missing.status_code == 401
    assert missing.json()["code"] == "AUTH_REQUIRED"

    invalid = http.get("/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert invalid.status_code == 401
    assert invalid.json()["code"] == "AUTH_TOKEN_INVALID"

    bad_login = http.post(
        "/auth/login", json={"email": user_a.email, "password": "WrongPassword123"}
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["code"] == "AUTH_INVALID_CREDENTIALS"


def test_upload_media_and_idor_isolation(
    http: httpx.Client, user_a: E2eUser, user_b: E2eUser
) -> None:
    profile = create_profile(http, user_a, name="E2E 隔离测试")
    pid = profile["id"]
    assert profile["user_id"] == user_a.id
    assert profile["is_voice_consent_verified"] is False
    assert profile["voice_consent_at"] is None
    assert profile["portrait_url"].startswith("/api/v1/media/")
    assert profile["ref_audio_url"].startswith("/api/v1/media/")
    for key_field in ("portrait_file_key", "ref_audio_file_key"):
        key = profile[key_field]
        assert not key.startswith("/") and ":" not in key and ".." not in key

    # Owner can read/list; list must not leak other users' profiles.
    own = http.get(f"/persona-profiles/{pid}", headers=user_a.headers)
    assert own.status_code == 200
    listed_a = http.get("/persona-profiles", headers=user_a.headers).json()["data"]["items"]
    assert any(item["id"] == pid for item in listed_a)
    listed_b = http.get("/persona-profiles", headers=user_b.headers).json()["data"]["items"]
    assert all(item["id"] != pid for item in listed_b)

    # IDOR: user B cannot read, delete, or play user A's profile/media.
    assert http.get(f"/persona-profiles/{pid}", headers=user_b.headers).status_code == 404
    assert http.delete(f"/persona-profiles/{pid}", headers=user_b.headers).status_code == 404
    portrait_path = profile["portrait_url"].removeprefix("/api/v1")
    audio_path = profile["ref_audio_url"].removeprefix("/api/v1")
    idor_media = http.get(portrait_path, headers=user_b.headers)
    assert idor_media.status_code == 404
    idor_audio = http.get(audio_path, headers=user_b.headers)
    assert idor_audio.status_code == 404
    assert http.get(portrait_path).status_code == 401

    # Owner playback: full, Range 206, and ?token= alternative.
    full = http.get(portrait_path, headers=user_a.headers)
    assert full.status_code == 200 and full.content == PNG_BYTES
    ranged = http.get(portrait_path, headers={**user_a.headers, "Range": "bytes=0-3"})
    assert ranged.status_code == 206
    assert ranged.content == PNG_BYTES[:4]
    assert ranged.headers["accept-ranges"] == "bytes"
    bad_range = http.get(portrait_path, headers={**user_a.headers, "Range": "bytes=999999-"})
    assert bad_range.status_code == 416
    token_play = http.get(f"{portrait_path}?token={user_a.token}")
    assert token_play.status_code == 200 and token_play.content == PNG_BYTES

    # Upload hardening: magic bytes beat extension/MIME.
    fake_portrait = http.post(
        "/persona-profiles",
        headers=user_a.headers,
        data={"name": "fake"},
        files={
            "portrait_file": ("fake.jpg", b"not an image at all", "image/jpeg"),
            "ref_audio_file": ("ref.wav", silent_wav_bytes(), "audio/wav"),
        },
    )
    assert fake_portrait.status_code == 400
    assert fake_portrait.json()["code"] == "FILE_INVALID_TYPE"

    webm_ref = http.post(
        "/persona-profiles",
        headers=user_a.headers,
        data={"name": "webm-ref"},
        files={
            "portrait_file": ("p.png", PNG_BYTES, "image/png"),
            "ref_audio_file": ("ref.webm", b"\x1a\x45\xdf\xa3" + b"\x00" * 64, "audio/webm"),
        },
    )
    assert webm_ref.status_code == 400
    assert webm_ref.json()["code"] == "FILE_INVALID_TYPE"

    truncated_signature = http.post(
        "/persona-profiles",
        headers=user_a.headers,
        data={"name": "t"},
        files={
            "portrait_file": ("p.png", PNG_BYTES[:5], "image/png"),
            "ref_audio_file": ("r.wav", silent_wav_bytes(), "audio/wav"),
        },
    )
    assert truncated_signature.status_code == 400

    blank = http.post(
        "/persona-profiles",
        headers=user_a.headers,
        data={"name": "   "},
        files={
            "portrait_file": ("p.png", PNG_BYTES, "image/png"),
            "ref_audio_file": ("r.wav", silent_wav_bytes(), "audio/wav"),
        },
    )
    assert blank.status_code in (400, 422)


def test_session_gates_unverified_and_cascade(
    http: httpx.Client, user_a: E2eUser, user_b: E2eUser
) -> None:
    profile_b = create_profile(http, user_b, name="E2E B 未授权")

    # Unverified persona -> 403 CONSENT_NOT_VERIFIED (both delivery types).
    for delivery_type in ("realtime_stream", "turn_mp4"):
        resp = http.post(
            "/sessions",
            headers=user_b.headers,
            json={
                "persona_profile_id": profile_b["id"],
                "interaction_mode": "voice_direct",
                "delivery_type": delivery_type,
                "locale": "zh-CN",
            },
        )
        assert resp.status_code == 403, resp.text
        assert resp.json()["code"] == "CONSENT_NOT_VERIFIED"

    # cascade is reserved only -> 400 MODEL_UNSUPPORTED_MODE.
    cascade = http.post(
        "/sessions",
        headers=user_b.headers,
        json={
            "persona_profile_id": profile_b["id"],
            "interaction_mode": "cascade",
            "delivery_type": "realtime_stream",
            "locale": "zh-CN",
        },
    )
    assert cascade.status_code == 400
    assert cascade.json()["code"] == "MODEL_UNSUPPORTED_MODE"

    # IDOR: A cannot create a session on B's profile (404).
    idor_session = http.post(
        "/sessions",
        headers=user_a.headers,
        json={
            "persona_profile_id": profile_b["id"],
            "interaction_mode": "voice_direct",
            "delivery_type": "realtime_stream",
            "locale": "zh-CN",
        },
    )
    assert idor_session.status_code == 404

    # Unauthenticated session creation -> 401.
    anon = http.post(
        "/sessions",
        json={
            "persona_profile_id": profile_b["id"],
            "interaction_mode": "voice_direct",
            "delivery_type": "realtime_stream",
            "locale": "zh-CN",
        },
    )
    assert anon.status_code == 401


def test_real_consent_flow_and_session_creation(
    http: httpx.Client, user_a: E2eUser, user_b: E2eUser, verified_profile: dict
) -> None:
    profile = verified_profile["profile"]
    pid = profile["id"]

    # Challenge was single-use: replaying it must fail with CONSENT_CHALLENGE_INVALID.
    replay = http.post(
        f"/persona-profiles/{pid}/voice-consent/verify",
        headers=user_a.headers,
        data={"challenge_id": verified_profile["challenge_id"]},
        files={"audio_file": ("replay.wav", silent_wav_bytes(), "audio/wav")},
    )
    assert replay.status_code == 400
    assert replay.json()["code"] == "CONSENT_CHALLENGE_INVALID"

    # profile now marked verified with timestamp.
    refreshed = http.get(f"/persona-profiles/{pid}", headers=user_a.headers).json()["data"]
    assert refreshed["is_voice_consent_verified"] is True
    assert refreshed["voice_consent_at"]

    # IDOR on consent start/verify for user B -> 404.
    b_start = http.post(f"/persona-profiles/{pid}/voice-consent/start", headers=user_b.headers)
    assert b_start.status_code == 404
    b_verify = http.post(
        f"/persona-profiles/{pid}/voice-consent/verify",
        headers=user_b.headers,
        data={"challenge_id": verified_profile["challenge_id"]},
        files={"audio_file": ("x.wav", silent_wav_bytes(), "audio/wav")},
    )
    assert b_verify.status_code == 404

    # Verified profile can create both delivery types with SessionCreated fields.
    rt = http.post(
        "/sessions",
        headers=user_a.headers,
        json={
            "persona_profile_id": pid,
            "interaction_mode": "voice_direct",
            "delivery_type": "realtime_stream",
            "locale": "zh-CN",
        },
    )
    rt_data = require_session_created_or_skip(rt)
    assert rt.status_code == 201, rt.text
    assert set(rt_data) >= {
        "id",
        "persona_profile_id",
        "interaction_mode",
        "delivery_type",
        "status",
        "worker_session_id",
        "ws_path",
        "locale",
        "created_at",
    }
    assert rt_data["persona_profile_id"] == pid
    assert rt_data["interaction_mode"] == "voice_direct"
    assert rt_data["delivery_type"] == "realtime_stream"
    assert rt_data["status"] == "created"
    assert rt_data["ws_path"] == f"/ws/v1/sessions/{rt_data['id']}"

    mp4 = http.post(
        "/sessions",
        headers=user_a.headers,
        json={
            "persona_profile_id": pid,
            "interaction_mode": "voice_direct",
            "delivery_type": "turn_mp4",
            "locale": "zh-CN",
        },
    )
    mp4_data = require_session_created_or_skip(mp4)
    assert mp4.status_code == 201, mp4.text
    assert mp4_data["delivery_type"] == "turn_mp4"
    assert mp4_data["ws_path"] is None

    # Verified profile still rejects cascade.
    cascade = http.post(
        "/sessions",
        headers=user_a.headers,
        json={
            "persona_profile_id": pid,
            "interaction_mode": "cascade",
            "delivery_type": "turn_mp4",
            "locale": "zh-CN",
        },
    )
    assert cascade.status_code == 400
    assert cascade.json()["code"] == "MODEL_UNSUPPORTED_MODE"


def test_consent_challenge_digits_range_and_single_pending(
    http: httpx.Client, user_a: E2eUser
) -> None:
    profile = create_profile(http, user_a, name="E2E 挑战测试")
    pid = profile["id"]
    first = http.post(f"/persona-profiles/{pid}/voice-consent/start", headers=user_a.headers)
    assert first.status_code == 200, first.text
    text = first.json()["data"]["challenge_text"]
    match = re.search(r"(\d{4})", text)
    assert match, f"challenge_text missing 4-digit code: {text}"
    assert 1000 <= int(match.group(1)) <= 9999

    # A second start invalidates the previous pending challenge.
    second = http.post(f"/persona-profiles/{pid}/voice-consent/start", headers=user_a.headers)
    assert second.status_code == 200
    old_challenge = first.json()["data"]["challenge_id"]
    stale = http.post(
        f"/persona-profiles/{pid}/voice-consent/verify",
        headers=user_a.headers,
        data={"challenge_id": old_challenge},
        files={"audio_file": ("x.wav", silent_wav_bytes(), "audio/wav")},
    )
    assert stale.status_code == 400
    assert stale.json()["code"] == "CONSENT_CHALLENGE_INVALID"

    # Invalid challenge id format.
    bad_id = http.post(
        f"/persona-profiles/{pid}/voice-consent/verify",
        headers=user_a.headers,
        data={"challenge_id": "not-a-uuid"},
        files={"audio_file": ("x.wav", silent_wav_bytes(), "audio/wav")},
    )
    assert bad_id.status_code == 400
    assert bad_id.json()["code"] == "CONSENT_CHALLENGE_INVALID"


def test_delete_profile_after_session_is_clean(
    http: httpx.Client, user_a: E2eUser, verified_profile: dict
) -> None:
    """Deleting a profile that has dependent sessions must not 500.

    Expected: 200 deletion (cascading/cleaning dependent rows) or a documented
    409 domain error. A 500 INTERNAL_ERROR (FK RESTRICT violation) is a defect.
    """
    profile = verified_profile["profile"]
    pid = profile["id"]
    session = http.post(
        "/sessions",
        headers=user_a.headers,
        json={
            "persona_profile_id": pid,
            "interaction_mode": "voice_direct",
            "delivery_type": "turn_mp4",
            "locale": "zh-CN",
        },
    )
    require_session_created_or_skip(session)
    assert session.status_code == 201

    deleted = http.delete(f"/persona-profiles/{pid}", headers=user_a.headers)
    assert deleted.status_code == 200, (
        f"DELETE /persona-profiles/{pid} with dependent session returned "
        f"{deleted.status_code}: {deleted.text}"
    )
    assert deleted.json()["data"]["deleted"] is True
    assert http.get(f"/persona-profiles/{pid}", headers=user_a.headers).status_code == 404
