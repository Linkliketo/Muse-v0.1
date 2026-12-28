"""Shared test helpers (valid tiny media bytes, auth/profile helpers)."""

from __future__ import annotations

import re
import time

import httpx
from sqlalchemy import select

from app.core.errors import AppError, ErrorCode
from app.models.entities import User
from app.services.email_service import EmailSendError
from app.services.model_bridge import BridgeTurnResult

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 32
WEBP_BYTES = b"RIFF" + (24).to_bytes(4, "little") + b"WEBP" + b"\x00" * 24
WAV_BYTES = b"RIFF" + (36).to_bytes(4, "little") + b"WAVEfmt " + b"\x00" * 28
MP3_BYTES = b"ID3\x04\x00\x00" + b"\x00" * 32
OGG_BYTES = b"OggS" + b"\x00" * 32
WEBM_BYTES = b"\x1a\x45\xdf\xa3" + b"\x00" * 32


class RecordingEmailSender:
    """Test email sender that records messages and can simulate delivery failures."""

    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []
        self.fail_next = False
        self.fail_always = False

    async def send(
        self, *, to: str, subject: str, body: str, html_body: str | None = None
    ) -> None:
        if self.fail_always or self.fail_next:
            self.fail_next = False
            raise EmailSendError("simulated delivery failure")
        self.messages.append(
            {
                "to": to.lower(),
                "subject": subject,
                "body": body,
                "html_body": html_body,
            }
        )

    def messages_to(self, email: str) -> list[dict[str, str]]:
        return [m for m in self.messages if m["to"] == email.strip().lower()]

    def latest_code(self, email: str) -> str:
        for message in reversed(self.messages_to(email)):
            match = re.search(r"Code:\s*(\d{4})", message["body"])
            if match:
                return match.group(1)
        raise AssertionError(f"no verification code email found for {email}")

    def latest_pass_plain(self, email: str) -> str:
        for message in reversed(self.messages_to(email)):
            match = re.search(r"Pass:\s*(SL-MUSE-[A-Z0-9-]+)", message["body"])
            if match:
                return match.group(1)
        raise AssertionError(f"no pass email found for {email}")


def _app_sender(client: httpx.AsyncClient) -> RecordingEmailSender:
    sender = client._transport.app.state.email_sender
    assert isinstance(sender, RecordingEmailSender)
    return sender


async def request_email_code(
    client: httpx.AsyncClient, email: str, purpose: str = "register"
) -> tuple[httpx.Response, str]:
    response = await client.post(
        "/api/v1/auth/email-code", json={"email": email, "purpose": purpose}
    )
    if response.status_code != 200:
        return response, ""
    return response, _app_sender(client).latest_code(email)


async def clear_email_cooldown(
    client: httpx.AsyncClient, email: str, purpose: str = "register"
) -> None:
    app = client._transport.app
    await app.state.resources.redis_cache.delete(
        f"email_code:cooldown:{purpose}:{email.strip().lower()}"
    )


async def register_user(
    client: httpx.AsyncClient,
    email: str = "alice@example.com",
    password: str = "Passw0rd123",
    nickname: str | None = "Alice",
) -> tuple[dict[str, str], dict]:
    send_response, code = await request_email_code(client, email, "register")
    assert send_response.status_code == 200, send_response.text
    body = {"email": email, "password": password, "email_code": code}
    if nickname is not None:
        body["nickname"] = nickname
    response = await client.post("/api/v1/auth/register", json=body)
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return headers, data


def profile_files(portrait: bytes = PNG_BYTES, audio: bytes = WAV_BYTES):
    return {
        "portrait_file": ("portrait.png", portrait, "image/png"),
        "ref_audio_file": ("ref.wav", audio, "audio/wav"),
    }


async def create_profile(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    name: str = "Alice Persona",
    *,
    portrait: bytes = PNG_BYTES,
    audio: bytes = WAV_BYTES,
) -> dict:
    response = await client.post(
        "/api/v1/persona-profiles",
        headers=headers,
        data={"name": name},
        files=profile_files(portrait, audio),
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def verify_profile_consent(
    client: httpx.AsyncClient, headers: dict[str, str], profile_id: str
) -> dict:
    start = await client.post(
        f"/api/v1/persona-profiles/{profile_id}/voice-consent/start", headers=headers
    )
    assert start.status_code == 200, start.text
    challenge = start.json()["data"]
    verify = await client.post(
        f"/api/v1/persona-profiles/{profile_id}/voice-consent/verify",
        headers=headers,
        data={"challenge_id": challenge["challenge_id"]},
        files={"audio_file": ("reading.wav", WAV_BYTES, "audio/wav")},
    )
    assert verify.status_code == 200, verify.text
    return verify.json()["data"]


async def promote_to_admin(db_session, email: str) -> None:
    user = await db_session.scalar(select(User).where(User.email == email.strip().lower()))
    assert user is not None
    user.role = "admin"
    await db_session.commit()


class FakeRedis:
    """In-memory Redis-C stand-in (INCR/EXPIRE/TTL/GET/SET/DELETE)."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.ttls: dict[str, int] = {}
        self.values: dict[str, str] = {}

    async def incr(self, key: str) -> int:
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key: str, ttl: int) -> bool:
        self.ttls[key] = ttl
        return True

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.values[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def get(self, key: str) -> str | None:
        return self.values.get(key)

    async def ttl(self, key: str) -> int:
        if key in self.values or key in self.counts:
            return self.ttls.get(key, -1)
        return -2

    async def delete(self, key: str) -> int:
        removed = False
        for store in (self.counts, self.values, self.ttls):
            if key in store:
                del store[key]
                removed = True
        return 1 if removed else 0

    async def aclose(self) -> None:
        return None


class FakeModelBridgeClient:
    """In-memory stand-in for the Muse-model session bridge (M2 tests)."""

    def __init__(self) -> None:
        self.created_sessions: list[dict] = []
        self.turn_calls: list[dict] = []
        self.closed: list[str] = []
        self.fail_create = False
        self.fail_turn = False
        self.reply_text = "你好，我是 Sentiluna Muse 数字人。"
        self.audio_bytes = WAV_BYTES
        self.audio_mime_type = "audio/wav"
        self.video_bytes = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
        self.video_mime_type = "video/mp4"
        self.duration_ms = 1500
        self.latency_ms = 123

    async def create_session(self, **kwargs) -> str:
        self.created_sessions.append(kwargs)
        if self.fail_create:
            raise AppError(503, ErrorCode.MODEL_UNAVAILABLE, "model service unavailable")
        return f"ws-{kwargs['session_id'][:8]}"

    async def turn_mp4(
        self, worker_session_id: str, *, audio_bytes: bytes, audio_filename: str, audio_mime: str, turn_id: str
    ) -> BridgeTurnResult:
        self.turn_calls.append(
            {
                "worker_session_id": worker_session_id,
                "audio_bytes": audio_bytes,
                "audio_filename": audio_filename,
                "audio_mime": audio_mime,
                "turn_id": turn_id,
            }
        )
        if self.fail_turn:
            raise AppError(503, ErrorCode.MODEL_UNAVAILABLE, "model service unavailable")
        return BridgeTurnResult(
            reply_text=self.reply_text,
            audio_bytes=self.audio_bytes,
            audio_mime_type=self.audio_mime_type,
            video_bytes=self.video_bytes,
            video_mime_type=self.video_mime_type,
            duration_ms=self.duration_ms,
            latency_ms=self.latency_ms,
        )

    async def close_session(self, worker_session_id: str) -> None:
        self.closed.append(worker_session_id)

    async def aclose(self) -> None:
        return None
