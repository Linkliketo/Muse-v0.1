"""Shared pytest fixtures for backend tests."""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        muse_env="test",
        backend_database_url=(
            "mysql+aiomysql://muse:super_secret_pw@127.0.0.1:1/muse?charset=utf8mb4"
        ),
        redis_q_url="redis://127.0.0.1:1/0",
        redis_c_url="redis://127.0.0.1:2/0",
        health_check_timeout_ms=200,
        jwt_secret_key="test-only-signing-key-not-for-production",
    )


@pytest.fixture
async def client(test_settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(test_settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as async_client:
            yield async_client
