"""Regression tests for DB resource construction (aiomysql connect_args)."""

from __future__ import annotations

import inspect

import aiomysql

from app import resources as resources_module
from app.core.config import Settings
from app.resources import AppResources


async def test_mysql_connect_args_match_aiomysql_connect_signature(
    test_settings: Settings, monkeypatch
) -> None:
    """aiomysql.connect must not receive PyMySQL-only read_timeout/write_timeout.

    Regression for MUSE-M0-01 bug: passing read_timeout/write_timeout raised
    ``TypeError: connect() got an unexpected keyword argument 'read_timeout'``
    and made /api/v1/health report db=down even when MySQL was reachable.
    """
    captured: dict[str, dict] = {}
    original = resources_module.create_async_engine

    def spy(url: str, **kwargs):
        captured["kwargs"] = kwargs
        return original(url, **kwargs)

    monkeypatch.setattr(resources_module, "create_async_engine", spy)

    resources = AppResources(test_settings)
    try:
        connect_args = captured["kwargs"]["connect_args"]
        accepted = set(inspect.signature(aiomysql.connect).parameters)
        unexpected = set(connect_args) - accepted

        assert unexpected == set(), f"aiomysql.connect rejects connect_args: {sorted(unexpected)}"
        assert "read_timeout" not in connect_args
        assert "write_timeout" not in connect_args
        assert connect_args["connect_timeout"] >= 1
        assert connect_args["charset"] == "utf8mb4"
    finally:
        await resources.close()
