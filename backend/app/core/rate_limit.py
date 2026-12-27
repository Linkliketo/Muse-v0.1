"""Redis-C fixed-window rate limiting.

If Redis-C is unreachable the limiter fails open and logs a warning, so auth
stays available while the health endpoint reports Redis as degraded.
"""

from __future__ import annotations

import logging
import time

import redis.asyncio as aioredis

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)


async def enforce_rate_limit(
    settings: Settings,
    redis_client: aioredis.Redis,
    *,
    bucket: str,
    subject: str,
    limit: int,
    window_seconds: int = 60,
) -> None:
    if not settings.rate_limit_enabled:
        return
    now = int(time.time())
    window_index = now // window_seconds
    key = f"rl:{bucket}:{subject}:{window_seconds}:{window_index}"
    try:
        count = await redis_client.incr(key)
        if count == 1:
            await redis_client.expire(key, window_seconds + 1)
    except Exception as exc:  # noqa: BLE001 - fail open on limiter outage
        logger.warning("rate limit skipped (redis error: %s)", type(exc).__name__)
        return
    if count > limit:
        retry_after = max(1, window_seconds - (now % window_seconds))
        raise AppError(
            429,
            ErrorCode.AUTH_RATE_LIMITED,
            "too many requests, please try again later",
            headers={"Retry-After": str(retry_after)},
        )
