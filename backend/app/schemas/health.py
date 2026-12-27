"""Health endpoint response models (no connection strings or secrets exposed)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ComponentHealth(BaseModel):
    status: str = Field(description="ok or down")
    latency_ms: float | None = Field(default=None, description="Probe latency in ms")


class RedisHealth(BaseModel):
    status: str = Field(description="ok, degraded or down")
    latency_ms: float | None = Field(default=None)
    queue: ComponentHealth
    cache: ComponentHealth


class HealthData(BaseModel):
    status: str = Field(description="ok when db and both Redis instances are reachable, else degraded")
    version: str
    db: ComponentHealth
    redis: RedisHealth


class HealthEnvelope(BaseModel):
    code: str = "OK"
    message: str = ""
    data: HealthData
    trace_id: str
