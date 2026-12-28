"""Aggregate router for /api/v1."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    account,
    admin,
    auth,
    health,
    media,
    models,
    pass_applications,
    passes,
    persona_profiles,
    series,
    sessions,
    voice_consent,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(auth.me_router)
api_router.include_router(models.router)
api_router.include_router(persona_profiles.router)
api_router.include_router(voice_consent.router)
api_router.include_router(sessions.router)
api_router.include_router(media.router)
api_router.include_router(passes.router)
api_router.include_router(account.router)
api_router.include_router(series.router)
api_router.include_router(pass_applications.user_router)
api_router.include_router(pass_applications.admin_router)
api_router.include_router(admin.router)
