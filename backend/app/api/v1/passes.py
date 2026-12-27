"""Pass preview/redeem endpoints (logged-in users only)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_app_settings,
    get_db,
    get_pass_user,
    get_resources,
)
from app.core.config import Settings
from app.core.errors import ErrorCode, envelope
from app.models.entities import User
from app.resources import AppResources
from app.schemas.passes import PassPlainRequest
from app.services.pass_service import preview_pass, redeem_pass

router = APIRouter(prefix="/passes", tags=["passes"])


@router.post("/preview")
async def preview(
    body: PassPlainRequest,
    user: User = Depends(get_pass_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    resources: AppResources = Depends(get_resources),
) -> dict:
    result = await preview_pass(
        db, resources.redis_cache, settings, user, body.pass_plain
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@router.post("/redeem")
async def redeem(
    body: PassPlainRequest,
    idempotency_key: UUID = Header(..., alias="Idempotency-Key"),
    user: User = Depends(get_pass_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    resources: AppResources = Depends(get_resources),
) -> dict:
    result = await redeem_pass(
        db,
        resources.redis_cache,
        settings,
        user,
        body.pass_plain,
        str(idempotency_key),
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)
