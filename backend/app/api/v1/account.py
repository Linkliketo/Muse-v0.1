"""GET /api/v1/account/summary."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.errors import ErrorCode, envelope
from app.models.entities import User
from app.services.account_service import build_account_summary

router = APIRouter(prefix="/account", tags=["account"])


@router.get("/summary")
async def summary(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await build_account_summary(db, user)
    return envelope(result.model_dump(mode="json"), code=ErrorCode.OK)
