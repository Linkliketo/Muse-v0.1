"""Account summary schema (contract v0.2.0)."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from app.schemas.auth import UserOut
from app.schemas.model import ModelSummaryOut
from app.schemas.pass_applications import AccountPassGrantOut
from app.schemas.passes import EntitlementSummaryOut


class UsageTodayOut(BaseModel):
    usage_date: date
    turns_used: int
    video_seconds_used: int


class AccountSummaryOut(BaseModel):
    user: UserOut
    role: str
    entitlements: list[EntitlementSummaryOut]
    usage_today: UsageTodayOut
    models: list[ModelSummaryOut]
    granted_passes: list[AccountPassGrantOut]
