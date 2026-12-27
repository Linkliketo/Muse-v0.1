"""Tests for M0 health endpoint and error envelope."""

from __future__ import annotations

import httpx

from app.api.v1 import health as health_module
from app.schemas.health import ComponentHealth


async def test_health_returns_200_degraded_when_dependencies_down(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "OK"
    assert body["message"] == ""
    assert body["trace_id"]

    data = body["data"]
    assert data["status"] == "degraded"
    assert data["version"] == "0.1.0"
    assert data["db"]["status"] == "down"
    assert data["redis"]["status"] == "down"
    assert data["redis"]["queue"]["status"] == "down"
    assert data["redis"]["cache"]["status"] == "down"


async def test_health_never_leaks_credentials_or_dsns(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    raw = response.text

    assert "super_secret_pw" not in raw
    assert "postgresql" not in raw
    assert "redis://" not in raw
    assert "127.0.0.1" not in raw


async def test_health_ok_when_all_components_reachable(
    client: httpx.AsyncClient, monkeypatch
) -> None:
    async def fake_db(*_args, **_kwargs) -> ComponentHealth:
        return ComponentHealth(status="ok", latency_ms=1.25)

    async def fake_redis(*_args, **_kwargs) -> ComponentHealth:
        return ComponentHealth(status="ok", latency_ms=0.5)

    monkeypatch.setattr(health_module, "_probe_postgres", fake_db)
    monkeypatch.setattr(health_module, "_probe_redis", fake_redis)

    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    data = body["data"]
    assert data["status"] == "ok"
    assert data["db"] == {"status": "ok", "latency_ms": 1.25}
    assert data["redis"]["status"] == "ok"
    assert data["redis"]["queue"]["status"] == "ok"
    assert data["redis"]["cache"]["status"] == "ok"


async def test_trace_id_header_is_generated_and_echoed(client: httpx.AsyncClient) -> None:
    first = await client.get("/api/v1/health")
    assert first.headers["x-request-id"]
    assert first.headers["x-request-id"] == first.json()["trace_id"]

    second = await client.get("/api/v1/health", headers={"X-Request-ID": "trace-abc-123"})
    assert second.headers["x-request-id"] == "trace-abc-123"
    assert second.json()["trace_id"] == "trace-abc-123"


async def test_unknown_route_uses_error_envelope(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "RESOURCE_NOT_FOUND"
    assert body["data"] is None
    assert body["trace_id"]
