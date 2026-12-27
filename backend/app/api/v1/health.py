"""GET /api/v1/health: liveness plus PostgreSQL / Redis-Q / Redis-C reachability."""

from __future__ import annotations

import asyncio
import logging
from time import perf_counter

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.api.deps import get_app_settings, get_resources
from app.core.config import Settings
from app.core.errors import ErrorCode, envelope, get_trace_id
from app.resources import AppResources
from app.schemas.health import ComponentHealth, HealthData, HealthEnvelope, RedisHealth

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


async def _probe_postgres(resources: AppResources, timeout_s: float) -> ComponentHealth:
    started = perf_counter()
    try:
        async with asyncio.timeout(timeout_s):
            async with resources.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - health probe must never raise
        logger.warning("postgres health probe failed: %s", type(exc).__name__)
        return ComponentHealth(
            status="down",
            latency_ms=round((perf_counter() - started) * 1000, 2),
        )
    return ComponentHealth(
        status="ok",
        latency_ms=round((perf_counter() - started) * 1000, 2),
    )


async def _probe_redis(client: object, timeout_s: float) -> ComponentHealth:
    started = perf_counter()
    try:
        async with asyncio.timeout(timeout_s):
            pong = await client.ping()  # type: ignore[attr-defined]
        if not pong:
            raise RuntimeError("unexpected redis ping reply")
    except Exception as exc:  # noqa: BLE001 - health probe must never raise
        logger.warning("redis health probe failed: %s", type(exc).__name__)
        return ComponentHealth(
            status="down",
            latency_ms=round((perf_counter() - started) * 1000, 2),
        )
    return ComponentHealth(
        status="ok",
        latency_ms=round((perf_counter() - started) * 1000, 2),
    )


async def build_health(resources: AppResources, settings: Settings) -> HealthData:
    timeout_s = settings.health_check_timeout_seconds
    queue_task = asyncio.create_task(_probe_redis(resources.redis_queue, timeout_s))
    cache_task = asyncio.create_task(_probe_redis(resources.redis_cache, timeout_s))
    db_health = await _probe_postgres(resources, timeout_s)
    queue_health, cache_health = await asyncio.gather(queue_task, cache_task)

    if queue_health.status == "ok" and cache_health.status == "ok":
        redis_status = "ok"
    elif queue_health.status == "down" and cache_health.status == "down":
        redis_status = "down"
    else:
        redis_status = "degraded"

    redis_latencies = [
        item.latency_ms for item in (queue_health, cache_health) if item.latency_ms is not None
    ]
    redis_health = RedisHealth(
        status=redis_status,
        latency_ms=max(redis_latencies) if redis_latencies else None,
        queue=queue_health,
        cache=cache_health,
    )

    overall = "ok" if db_health.status == "ok" and redis_status == "ok" else "degraded"
    return HealthData(
        status=overall,
        version=settings.app_version,
        db=db_health,
        redis=redis_health,
    )


@router.get("/health", response_model=HealthEnvelope, summary="Service health check")
async def health(
    settings: Settings = Depends(get_app_settings),
    resources: AppResources = Depends(get_resources),
) -> dict:
    data = await build_health(resources, settings)
    return envelope(data.model_dump(), code=ErrorCode.OK, trace_id=get_trace_id())
