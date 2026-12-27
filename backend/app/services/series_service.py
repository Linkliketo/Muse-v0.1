"""Series launch-notification email subscription (idempotent)."""

from __future__ import annotations

import logging
import secrets

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.ids import new_uuid
from app.core.rate_limit import enforce_rate_limit
from app.core.time import utcnow
from app.core.validation import validate_locale
from app.models.entities import EmailSubscription, ModelSeries
from app.schemas.series import SeriesSubscribeRequest, SeriesSubscribeResponse

logger = logging.getLogger(__name__)


async def subscribe_series(
    db: AsyncSession,
    settings: Settings,
    redis_cache: aioredis.Redis,
    *,
    slug: str,
    payload: SeriesSubscribeRequest,
    ip: str | None,
) -> SeriesSubscribeResponse:
    await enforce_rate_limit(
        settings,
        redis_cache,
        bucket="series_subscribe_ip",
        subject=ip or "unknown",
        limit=settings.subscribe_ip_limit_per_minute,
    )
    series = await db.scalar(select(ModelSeries).where(ModelSeries.slug == slug))
    if series is None:
        raise AppError(404, ErrorCode.RESOURCE_NOT_FOUND, "series not found")

    email = str(payload.email).strip().lower()
    locale = validate_locale(payload.locale)
    existing = await db.scalar(
        select(EmailSubscription).where(
            EmailSubscription.email == email,
            EmailSubscription.series_slug == series.slug,
        )
    )
    if existing is not None:
        if existing.locale != locale:
            existing.locale = locale
            await db.commit()
        return SeriesSubscribeResponse(
            series_slug=series.slug, email=email, locale=locale, is_subscribed=True
        )

    subscription = EmailSubscription(
        id=new_uuid(),
        email=email,
        series_slug=series.slug,
        locale=locale,
        unsubscribe_token=secrets.token_urlsafe(32),
        created_at=utcnow(),
    )
    db.add(subscription)
    try:
        await db.commit()
    except IntegrityError:
        # Concurrent duplicate subscription: idempotent 200.
        await db.rollback()
        existing = await db.scalar(
            select(EmailSubscription).where(
                EmailSubscription.email == email,
                EmailSubscription.series_slug == series.slug,
            )
        )
        if existing is None:
            raise
        if existing.locale != locale:
            existing.locale = locale
            await db.commit()
    return SeriesSubscribeResponse(
        series_slug=series.slug, email=email, locale=locale, is_subscribed=True
    )
