"""Session schemas (matches contracts/openapi.yaml)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from pydantic import UUID4


class SessionCreateRequest(BaseModel):
    persona_profile_id: UUID4
    interaction_mode: Literal["voice_direct", "cascade"]
    delivery_type: Literal["realtime_stream", "turn_mp4"]
    locale: Literal["zh-CN", "en-US"] = "zh-CN"


class SessionCreated(BaseModel):
    id: str
    persona_profile_id: str
    interaction_mode: str
    delivery_type: str
    status: str
    worker_session_id: str | None
    ws_path: str | None
    locale: str
    created_at: datetime
