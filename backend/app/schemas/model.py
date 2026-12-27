"""Model portal schemas (matches contracts/openapi.yaml ModelSummary)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

from app.core.constants import AI_GENERATED, NON_COMMERCIAL_NOTICE


class ModelSummaryOut(BaseModel):
    id: str
    model_key: str
    version_tag: str
    series_slug: str
    display_name_zh: str
    display_name_en: str
    description_zh: str | None = None
    description_en: str | None = None
    status: str
    access_type: str
    is_guest_allowed: bool
    is_download_allowed: bool
    is_mock: bool
    free_guest_quota: dict[str, Any] | None = None
    free_user_quota: dict[str, Any] | None = None
    default_quota_config: dict[str, Any] | None = None
    interaction_mode: str
    delivery_types: list[str]
    input_modalities: list[str]
    output_modalities: list[str]
    output_video_mode: str | None = None
    is_zh_supported: bool = True
    provider_type: str = "in_house"
    adapter_type: str = "video_mp4"
    render_mode: str = "video_mp4"
    can_use_now: bool
    required_action: Literal["none", "login", "redeem_pass", "maintenance", "coming_soon"]
    is_ai_generated: bool = AI_GENERATED
    non_commercial_notice: str = NON_COMMERCIAL_NOTICE


class AdminModelOut(ModelSummaryOut):
    engine_config: dict[str, Any] | None = None
    request_timeout_ms: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime
