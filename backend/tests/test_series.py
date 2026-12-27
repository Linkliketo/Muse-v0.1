"""Series subscription tests (contract v0.2.0)."""

from __future__ import annotations

import httpx
from fastapi import FastAPI
from sqlalchemy import func, select

from app.core.config import Settings
from app.models.entities import EmailSubscription
from tests.helpers import FakeRedis


async def test_subscribe_is_public_idempotent_and_hides_token(
    api_client: httpx.AsyncClient, db_session
) -> None:
    first = await api_client.post(
        "/api/v1/series/muse/subscribe", json={"email": "Sub@Example.com"}
    )
    assert first.status_code == 200, first.text
    data = first.json()["data"]
    assert data == {
        "series_slug": "muse",
        "email": "sub@example.com",
        "locale": "zh-CN",
        "is_subscribed": True,
    }
    assert "unsubscribe_token" not in first.text

    row = await db_session.scalar(select(EmailSubscription))
    assert row is not None
    assert row.email == "sub@example.com"
    assert row.series_slug == "muse"
    assert row.unsubscribe_token
    assert row.locale == "zh-CN"

    # Duplicate subscription returns 200 and updates locale idempotently.
    second = await api_client.post(
        "/api/v1/series/muse/subscribe",
        json={"email": "sub@example.com", "locale": "en-US"},
    )
    assert second.status_code == 200
    assert second.json()["data"]["locale"] == "en-US"
    count = await db_session.scalar(select(func.count()).select_from(EmailSubscription))
    assert count == 1
    await db_session.refresh(row)
    assert row.locale == "en-US"

    # Different series is a separate subscription.
    other = await api_client.post(
        "/api/v1/series/mirror/subscribe",
        json={"email": "sub@example.com", "locale": "en-US"},
    )
    assert other.status_code == 200
    assert other.json()["data"]["series_slug"] == "mirror"
    assert await db_session.scalar(select(func.count()).select_from(EmailSubscription)) == 2


async def test_subscribe_validation_and_unknown_series(api_client: httpx.AsyncClient) -> None:
    unknown = await api_client.post(
        "/api/v1/series/unknown/subscribe", json={"email": "a@example.com"}
    )
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "RESOURCE_NOT_FOUND"

    bad_email = await api_client.post(
        "/api/v1/series/muse/subscribe", json={"email": "not-an-email"}
    )
    assert bad_email.status_code == 422
    bad_locale = await api_client.post(
        "/api/v1/series/muse/subscribe",
        json={"email": "a@example.com", "locale": "fr-FR"},
    )
    assert bad_locale.status_code == 422


async def test_subscribe_ip_rate_limit(api_client: httpx.AsyncClient, api_app: FastAPI) -> None:
    api_app.state.resources.redis_cache = FakeRedis()
    settings: Settings = api_app.state.settings
    settings.rate_limit_enabled = True
    settings.subscribe_ip_limit_per_minute = 1

    first = await api_client.post(
        "/api/v1/series/muse/subscribe", json={"email": "rl1@example.com"}
    )
    assert first.status_code == 200
    second = await api_client.post(
        "/api/v1/series/muse/subscribe", json={"email": "rl2@example.com"}
    )
    assert second.status_code == 429
    assert second.json()["code"] == "AUTH_RATE_LIMITED"
    assert second.headers.get("retry-after")
