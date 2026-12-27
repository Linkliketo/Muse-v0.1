"""Rate limiting tests using an in-memory fake Redis-C."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI

from app.core.config import Settings
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from tests.helpers import create_profile, register_user


class FakeRedis:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.expires: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    async def expire(self, key: str, ttl: int) -> bool:
        self.expires[key] = ttl
        return True

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.counts[key] = 1
        if ex is not None:
            self.expires[key] = ex
        return True

    async def delete(self, key: str) -> int:
        return 1 if self.counts.pop(key, None) is not None else 0

    async def aclose(self) -> None:
        return None


async def test_fixed_window_limiter_blocks_after_limit() -> None:
    settings = Settings(
        muse_env="test",
        rate_limit_enabled=True,
        jwt_secret_key="test-only-key",
    )
    redis = FakeRedis()
    for _ in range(3):
        await enforce_rate_limit(
            settings, redis, bucket="login_ip", subject="1.2.3.4", limit=3, window_seconds=60
        )
    with pytest.raises(AppError) as exc_info:
        await enforce_rate_limit(
            settings, redis, bucket="login_ip", subject="1.2.3.4", limit=3, window_seconds=60
        )
    assert exc_info.value.status_code == 429
    assert exc_info.value.code == "AUTH_RATE_LIMITED"
    assert "Retry-After" in exc_info.value.headers

    # Different subject is unaffected
    await enforce_rate_limit(
        settings, redis, bucket="login_ip", subject="5.6.7.8", limit=3, window_seconds=60
    )


async def test_limiter_disabled_in_settings() -> None:
    settings = Settings(muse_env="test", rate_limit_enabled=False, jwt_secret_key="x")
    redis = FakeRedis()
    for _ in range(20):
        await enforce_rate_limit(
            settings, redis, bucket="login_ip", subject="1.2.3.4", limit=1, window_seconds=60
        )
    assert redis.counts == {}


async def test_login_rate_limit_returns_429(
    api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    fake = FakeRedis()
    api_app.state.resources.redis_cache = fake
    settings: Settings = api_app.state.settings
    settings.rate_limit_enabled = True
    settings.login_account_limit_per_minute = 2
    settings.login_ip_limit_per_minute = 100
    settings.register_ip_limit_per_minute = 100

    headers, _ = await _register(api_client)
    assert headers

    body = {"email": "limited@example.com", "password": "WrongPass123"}
    for _ in range(2):
        response = await api_client.post("/api/v1/auth/login", json=body)
        assert response.status_code == 401
    blocked = await api_client.post("/api/v1/auth/login", json=body)
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "AUTH_RATE_LIMITED"
    assert blocked.headers.get("retry-after")


async def _register(client: httpx.AsyncClient) -> tuple[dict, dict]:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "limited@example.com", "password": "Passw0rd123"},
    )
    assert response.status_code == 201
    data = response.json()["data"]
    return {"Authorization": f"Bearer {data['access_token']}"}, data


async def test_consent_start_is_rate_limited(
    api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    api_app.state.resources.redis_cache = FakeRedis()
    settings: Settings = api_app.state.settings
    settings.rate_limit_enabled = True
    settings.register_ip_limit_per_minute = 100
    settings.login_ip_limit_per_minute = 100
    settings.login_account_limit_per_minute = 100
    settings.consent_start_limit_per_minute = 1
    settings.consent_verify_limit_per_minute = 100

    headers, _ = await register_user(api_client, email="startlimit@example.com")
    profile = await create_profile(api_client, headers)
    url = f"/api/v1/persona-profiles/{profile['id']}/voice-consent/start"
    first = await api_client.post(url, headers=headers)
    assert first.status_code == 200
    second = await api_client.post(url, headers=headers)
    assert second.status_code == 429
    assert second.json()["code"] == "AUTH_RATE_LIMITED"
