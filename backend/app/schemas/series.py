"""Series subscription schemas (contract v0.2.0)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr


class SeriesSubscribeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    locale: Literal["zh-CN", "en-US"] = "zh-CN"


class SeriesSubscribeResponse(BaseModel):
    series_slug: str
    email: str
    locale: str
    is_subscribed: bool = True
