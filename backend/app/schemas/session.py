"""Session schemas (matches contracts/openapi.yaml)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import UUID4, BaseModel

from app.core.constants import AI_GENERATED, NON_COMMERCIAL_NOTICE


class SessionCreateRequest(BaseModel):
    persona_profile_id: UUID4
    model_version_id: UUID | None = None
    interaction_mode: Literal["voice_direct", "cascade"]
    delivery_type: Literal["realtime_stream", "turn_mp4"]
    locale: Literal["zh-CN", "en-US"] = "zh-CN"


class SessionCreated(BaseModel):
    id: str
    persona_profile_id: str
    model_version_id: str
    interaction_mode: str
    delivery_type: str
    status: str
    worker_session_id: str | None
    ws_path: str | None
    locale: str
    created_at: datetime
    is_ai_generated: bool = AI_GENERATED
    non_commercial_notice: str = NON_COMMERCIAL_NOTICE


class TurnMp4ResponseOut(BaseModel):
    turn_id: str
    reply_text: str
    audio_url: str
    video_mp4_url: str
    duration_ms: int
    is_ai_generated: bool = AI_GENERATED
    non_commercial_notice: str = NON_COMMERCIAL_NOTICE
