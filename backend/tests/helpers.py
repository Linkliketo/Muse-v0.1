"""Shared test helpers (valid tiny media bytes, auth/profile helpers)."""

from __future__ import annotations

import time

import httpx
from sqlalchemy import select

from app.models.entities import User

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 32
WEBP_BYTES = b"RIFF" + (24).to_bytes(4, "little") + b"WEBP" + b"\x00" * 24
WAV_BYTES = b"RIFF" + (36).to_bytes(4, "little") + b"WAVEfmt " + b"\x00" * 28
MP3_BYTES = b"ID3\x04\x00\x00" + b"\x00" * 32
OGG_BYTES = b"OggS" + b"\x00" * 32
WEBM_BYTES = b"\x1a\x45\xdf\xa3" + b"\x00" * 32


async def register_user(
    client: httpx.AsyncClient,
    email: str = "alice@example.com",
    password: str = "Passw0rd123",
    nickname: str | None = "Alice",
) -> tuple[dict[str, str], dict]:
    body = {"email": email, "password": password}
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
