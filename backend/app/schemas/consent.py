"""Voice consent schemas (matches contracts/openapi.yaml)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class VoiceConsentStartResponse(BaseModel):
    challenge_id: str
    challenge_text: str
    expires_at: datetime


class VoiceConsentVerifyResponse(BaseModel):
    is_voice_consent_verified: bool = True
    voice_consent_at: datetime
    match_score: float = Field(ge=0, le=1)
