"""GET /api/v1/account/summary."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_app_settings, get_current_user, get_db
from app.core.errors import ErrorCode, envelope
from app.models.entities import User
from app.core.config import Settings
from app.services.account_service import build_account_summary
from app.services.pass_application_service import get_account_grants

router = APIRouter(prefix="/account", tags=["account"])


@router.get("/summary")
async def summary(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    result = await build_account_summary(db, user, settings)
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)


@router.get("/pass-grants")
async def pass_grants(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    items = await get_account_grants(db, settings, user)
    return envelope(
        {"items": [item.model_dump(mode="json") for item in items]},
        code=ErrorCode.OK,
    )
