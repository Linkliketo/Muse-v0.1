"""Passes, entitlements and admin pass generation schemas (contract v0.2.0)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from app.core.validation import ALLOWED_TARGET_RE


class PassPlainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pass_plain: str = Field(min_length=1, max_length=64)


class QuotaConfigIn(BaseModel):
    daily_turns: StrictInt = Field(ge=0)
    daily_video_seconds: StrictInt = Field(ge=0)
    max_concurrency: StrictInt = Field(ge=1)

    @field_validator("daily_turns", "daily_video_seconds", "max_concurrency", mode="before")
    @classmethod
    def reject_bool(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("boolean is not a valid integer")
        return value


class PassApplicableModelOut(BaseModel):
    target: str
    series_slug: str | None
    model_key: str | None
    name_zh: str
    name_en: str


class PassPreviewOut(BaseModel):
    ticket_type: str
    duration_hours: int
    is_unlimited_quota: bool
    max_concurrency: int
    quota_config: dict[str, Any] | None
    scope_type: str
    allowed_targets: list[str]
    applicable_models: list[PassApplicableModelOut]


class EntitlementSummaryOut(BaseModel):
    id: str
    ticket_type: str
    status: str
    scope_type: str
    allowed_targets: list[str]
    is_unlimited_quota: bool
    max_concurrency: int
    quota_config: dict[str, Any] | None
    starts_at: datetime
    expires_at: datetime
    source_masked_pass: str | None


class RedeemResultOut(BaseModel):
    entitlement: EntitlementSummaryOut
    is_replayed: bool


class PassBatchCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    batch_name: str = Field(min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=500)
    ticket_type: Literal["tide_pass", "swell_pass"]
    scope_type: Literal["restricted", "unrestricted"]
    allowed_targets: list[str]
    quantity: StrictInt = Field(ge=1, le=5000)
    max_activations: StrictInt = Field(default=1, ge=1, le=100)
    duration_hours: StrictInt | None = Field(default=None, ge=1, le=8760)
    redeem_deadline_at: datetime | None = None
    is_unlimited_quota: bool | None = None
    max_concurrency: StrictInt | None = Field(default=None, ge=1, le=10)
    quota_config: QuotaConfigIn | None = None
    is_canary_allowed: bool = False

    @field_validator("quantity", "max_activations", "duration_hours", "max_concurrency", mode="before")
    @classmethod
    def reject_bool(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("boolean is not a valid integer")
        return value

    @field_validator("allowed_targets")
    @classmethod
    def validate_target_patterns(cls, value: list[str]) -> list[str]:
        for target in value:
            if not isinstance(target, str) or not ALLOWED_TARGET_RE.match(target):
                raise ValueError(
                    f"invalid target {target!r}; expected 'series:<slug>' or 'model:<model_key>'"
                )
        return value


class PassBatchOut(BaseModel):
    id: str
    batch_name: str
    note: str | None
    ticket_type: str
    scope_type: str
    allowed_targets: list[str]
    duration_hours: int
    is_unlimited_quota: bool
    max_concurrency: int
    quota_config: dict[str, Any] | None
    is_canary_allowed: bool
    quantity: int
    activated_count: int
    redeem_deadline_at: datetime | None
    created_by: str
    created_at: datetime


class PassCreatedOut(BaseModel):
    id: str
    pass_plain: str
    masked_pass: str
    invite_url: str
    status: str


class AdminPassGenerationOut(BaseModel):
    batch: PassBatchOut
    passes: list[PassCreatedOut]


class PassListItemOut(BaseModel):
    id: str
    batch_id: str
    masked_pass: str
    ticket_type: str
    status: str
    max_activations: int
    activated_count: int
    duration_hours: int
    scope_type: str
    allowed_targets: list[str]
    is_unlimited_quota: bool
    max_concurrency: int
    redeem_deadline_at: datetime | None
    created_at: datetime


class PassListOut(BaseModel):
    items: list[PassListItemOut]
    total: int


class PassBatchListOut(BaseModel):
    items: list[PassBatchOut]
