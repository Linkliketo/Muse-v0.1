"""Persona profile and media schemas (matches contracts/openapi.yaml)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class PersonaProfileOut(BaseModel):
    id: str
    user_id: str
    name: str
    portrait_file_key: str
    ref_audio_file_key: str
    portrait_url: str
    ref_audio_url: str
    is_voice_consent_verified: bool
    voice_consent_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PersonaDeletedOut(BaseModel):
    deleted: bool = True
