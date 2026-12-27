"""Aggregate router for /api/v1."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import auth, health, media, models, persona_profiles, sessions, voice_consent

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(auth.me_router)
api_router.include_router(models.router)
api_router.include_router(persona_profiles.router)
api_router.include_router(voice_consent.router)
api_router.include_router(sessions.router)
api_router.include_router(media.router)
