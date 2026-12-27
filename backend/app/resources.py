"""Long-lived async resources (MySQL engine via aiomysql, Redis clients).

Both engines/clients are lazy: creating them does not open a network connection,
so the API process can boot and serve /api/v1/health even when infra is down.
All calls are async and use bounded socket/connect timeouts.
"""

from __future__ import annotations

import math

import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings


class AppResources:
    def __init__(self, settings: Settings) -> None:
        timeout_s = settings.health_check_timeout_seconds

        # aiomysql.connect accepts connect_timeout (integer seconds) and charset;
        # read_timeout/write_timeout are PyMySQL-only and must NOT be passed here
        # (regression guarded by tests/test_resources.py). asyncio.timeout in the
        # health probes still enforces the precise millisecond budget.
        connect_timeout_s = max(1, math.ceil(timeout_s))
        if settings.backend_database_url.startswith("sqlite"):
            # Test-only engine (in-memory SQLite via aiosqlite).
            self.engine: AsyncEngine = create_async_engine(
                settings.backend_database_url,
                connect_args={"check_same_thread": False},
            )
        else:
            connect_args: dict[str, object] = {
                "connect_timeout": connect_timeout_s,
                "charset": "utf8mb4",
            }
            self.engine = create_async_engine(
                settings.backend_database_url,
                pool_size=settings.db_pool_size,
                max_overflow=settings.db_max_overflow,
                pool_timeout=settings.db_pool_timeout_seconds,
                pool_recycle=1800,
                connect_args=connect_args,
            )
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine,
            expire_on_commit=False,
        )

        self.redis_queue: aioredis.Redis = aioredis.from_url(
            settings.redis_q_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=timeout_s,
            socket_timeout=timeout_s,
        )
        self.redis_cache: aioredis.Redis = aioredis.from_url(
            settings.redis_c_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=timeout_s,
            socket_timeout=timeout_s,
        )

    async def close(self) -> None:
        await self.engine.dispose()
        await self.redis_queue.aclose()
        await self.redis_cache.aclose()
