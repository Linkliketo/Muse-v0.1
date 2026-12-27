"""POST /api/v1/series/{slug}/subscribe."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_app_settings, get_db, get_resources
from app.core.config import Settings
from app.core.errors import ErrorCode, envelope
from app.core.security import get_client_ip
from app.resources import AppResources
from app.schemas.series import SeriesSubscribeRequest
from app.services.series_service import subscribe_series

router = APIRouter(prefix="/series", tags=["series"])


@router.post("/{slug}/subscribe")
async def subscribe(
    slug: str,
    body: SeriesSubscribeRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    resources: AppResources = Depends(get_resources),
) -> dict:
    result = await subscribe_series(
        db,
        settings,
        resources.redis_cache,
        slug=slug,
        payload=body,
        ip=get_client_ip(request, settings),
    )
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)
