"""Shared pytest fixtures for backend tests."""

from __future__ import annotations

import asyncio

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.seed import seed_models
from app.db import Base
from app.main import create_app
from tests.helpers import FakeModelBridgeClient, FakeRedis, RecordingEmailSender


@pytest.fixture
def test_settings() -> Settings:
    """Settings for health tests: DB/Redis unreachable, no network needed."""
    return Settings(
        muse_env="test",
        backend_database_url="mysql+aiomysql://muse:super_secret_pw@127.0.0.1:1/muse",
        redis_q_url="redis://127.0.0.1:1/0",
        redis_c_url="redis://127.0.0.1:2/0",
        health_check_timeout_ms=200,
        jwt_secret_key="test-only-signing-key-not-for-production",
        bootstrap_admin_email="",
        bootstrap_admin_password="",
        email_sender="stub",
        smtp_host="smtp.test",
        smtp_username="sender@test",
        smtp_auth_code="test-auth-code-placeholder",
        smtp_from="sender@test",
    )


@pytest.fixture
async def client(test_settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(test_settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as async_client:
            yield async_client


@pytest.fixture
def api_settings(tmp_path: Path) -> Settings:
    """Settings for M1 API tests: in-memory SQLite, rate limit disabled, temp uploads."""
    return Settings(
        muse_env="test",
        backend_database_url="sqlite+aiosqlite:///:memory:",
        redis_q_url="redis://127.0.0.1:1/0",
        redis_c_url="redis://127.0.0.1:2/0",
        health_check_timeout_ms=50,
        jwt_secret_key="test-only-signing-key-not-for-production",
        rate_limit_enabled=False,
        upload_dir=tmp_path / "uploads",
        output_dir=tmp_path / "outputs",
        max_upload_size_mb=2,
        model_bridge_base_url="http://127.0.0.1:1",
        consent_asr_timeout_seconds=0.2,
        voice_consent_ttl_seconds=600,
        voice_consent_max_attempts=5,
        consent_match_threshold=0.8,
        bootstrap_admin_email="",
        bootstrap_admin_password="",
        email_sender="stub",
        smtp_host="smtp.test",
        smtp_username="sender@test",
        smtp_auth_code="test-auth-code-placeholder",
        smtp_from="sender@test",
        pass_encryption_key="test-only-pass-encryption-secret",
        public_web_base_url="https://sentiluna.linkling.cn",
    )


def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


@pytest.fixture
async def api_app(api_settings: Settings) -> AsyncIterator[FastAPI]:
    app = create_app(api_settings)
    async with app.router.lifespan_context(app):
        event.listen(app.state.resources.engine.sync_engine, "connect", _enable_sqlite_foreign_keys)
        async with app.state.resources.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with app.state.resources.session_factory() as session:
            await seed_models(session)
        # Deterministic in-memory Redis-C and recording email sender for tests.
        app.state.resources.redis_cache = FakeRedis()
        app.state.email_sender = RecordingEmailSender()
        app.state.model_bridge = FakeModelBridgeClient()
        yield app
        cleanup_tasks = list(getattr(app.state, "realtime_cleanup_tasks", set()))
        if cleanup_tasks:
            await asyncio.gather(*cleanup_tasks, return_exceptions=True)


@pytest.fixture
async def api_client(api_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=api_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client


class StubConsentAsr:
    """Deterministic ASR stub: returns the challenge text unless a transcript is set."""

    def __init__(self) -> None:
        self.transcript: str | None = None
        self.calls: list[dict] = []
        self.error: Exception | None = None

    async def transcribe(
        self,
        *,
        audio: bytes,
        filename: str,
        content_type: str,
        challenge_text: str,
        language: str = "zh",
    ) -> str:
        self.calls.append(
            {
                "audio_len": len(audio),
                "filename": filename,
                "content_type": content_type,
                "challenge_text": challenge_text,
                "language": language,
            }
        )
        if self.error is not None:
            raise self.error
        return self.transcript if self.transcript is not None else challenge_text


@pytest.fixture
def stub_asr(api_app: FastAPI) -> StubConsentAsr:
    stub = StubConsentAsr()
    api_app.state.consent_verifier = stub
    return stub


@pytest.fixture
async def db_session(api_app: FastAPI) -> AsyncIterator[AsyncSession]:
    async with api_app.state.resources.session_factory() as session:
        yield session


@pytest.fixture
def fake_bridge(api_app: FastAPI) -> FakeModelBridgeClient:
    bridge = api_app.state.model_bridge
    assert isinstance(bridge, FakeModelBridgeClient)
    return bridge
