"""Account summary aggregate (identity, entitlements, today's usage, models)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.time import utcnow
from app.models.entities import QuotaUsageDaily, User
from app.schemas.account import AccountSummaryOut, UsageTodayOut
from app.services.auth_service import user_to_out
from app.services.model_service import list_model_summaries
from app.services.pass_application_service import get_account_grants
from app.services.pass_service import get_entitlement_summaries


async def build_account_summary(
    db: AsyncSession, user: User, settings: Settings
) -> AccountSummaryOut:
    now = utcnow()
    entitlements = await get_entitlement_summaries(db, user.id, now)
    today = now.date()
    usage_row = await db.scalar(
        select(QuotaUsageDaily).where(
            QuotaUsageDaily.user_id == user.id,
            QuotaUsageDaily.usage_date == today,
        )
    )
    usage_today = UsageTodayOut(
        usage_date=today,
        turns_used=int(usage_row.turns_used) if usage_row else 0,
        video_seconds_used=int(usage_row.video_seconds_used) if usage_row else 0,
    )
    models = await list_model_summaries(db, user)
    granted_passes = await get_account_grants(db, settings, user)
    return AccountSummaryOut(
        user=user_to_out(user),
        role=user.role,
        entitlements=entitlements,
        usage_today=usage_today,
        models=models,
        granted_passes=granted_passes,
    )
