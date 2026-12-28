"""Pass application + grant schemas (contract v0.3.0)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.constants import IDENTITY_TYPES, SERIES_WHITELIST


def _strip_required(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be blank")
    return cleaned


class PassApplicationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact_email: EmailStr
    real_name: str = Field(min_length=1, max_length=64)
    organization: str = Field(min_length=1, max_length=128)
    department: str = Field(min_length=1, max_length=128)
    identity_type: Literal["student", "teacher", "researcher", "other"]
    education_info: str = Field(min_length=1, max_length=1000)
    reason: str = Field(min_length=1, max_length=1000)
    requested_series: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("real_name", "organization", "department", "education_info", "reason")
    @classmethod
    def strip_text(cls, value: str, info) -> str:
        return _strip_required(value, info.field_name)

    @field_validator("requested_series")
    @classmethod
    def whitelist_and_dedupe_series(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for slug in value:
            if slug not in SERIES_WHITELIST:
                raise ValueError(
                    f"unknown series {slug!r}; allowed: {', '.join(SERIES_WHITELIST)}"
                )
            if slug not in cleaned:
                cleaned.append(slug)
        if len(cleaned) > 5:
            raise ValueError("at most 5 requested_series are allowed")
        return cleaned


class PassApplicationOut(BaseModel):
    id: str
    user_id: str
    contact_email: str
    real_name: str
    organization: str
    department: str
    identity_type: str
    education_info: str
    reason: str
    requested_series: list[str]
    status: str
    review_note: str | None
    delivery_mode: str | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PassApplicationAdminOut(PassApplicationOut):
    user_email: str
    user_nickname: str | None = None


class PassApplicationListOut(BaseModel):
    items: list[PassApplicationOut]


class AdminPassApplicationListOut(BaseModel):
    items: list[PassApplicationAdminOut]


class PassApplicationApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pass_id: Any  # validated as UUID below via validator
    delivery_mode: Literal["email", "account"]
    note: str | None = Field(default=None, max_length=500)

    @field_validator("pass_id", mode="before")
    @classmethod
    def validate_uuid(cls, value: Any) -> str:
        import uuid

        if isinstance(value, uuid.UUID):
            return str(value)
        try:
            return str(uuid.UUID(str(value)))
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("pass_id must be a UUID") from exc

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class PassApplicationRejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        return _strip_required(value, "reason")


class PassGrantOut(BaseModel):
    id: str
    application_id: str
    pass_id: str
    user_id: str
    contact_email: str
    delivery_mode: str
    masked_pass: str
    status: str
    emailed_at: datetime | None
    claimed_at: datetime | None
    created_at: datetime


class AccountPassGrantOut(PassGrantOut):
    pass_plain: str | None


class PassGrantListOut(BaseModel):
    items: list[AccountPassGrantOut]
