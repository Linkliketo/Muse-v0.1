"""Append-only audit log helper (PRD Ch13/Ch15 audit_logs)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import new_uuid
from app.core.time import utcnow
from app.models.entities import AuditLog


async def write_audit_log(
    db: AsyncSession,
    *,
    admin_user_id: str,
    action: str,
    target_type: str,
    target_id: str | None,
    before_json: dict[str, Any] | None,
    after_json: dict[str, Any] | None,
    reason: str | None,
    ip: str | None,
) -> AuditLog:
    entry = AuditLog(
        id=new_uuid(),
        admin_user_id=admin_user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        before_json=before_json,
        after_json=after_json,
        reason=(reason or None),
        ip=(ip or "")[:64] or None,
        created_at=utcnow(),
    )
    db.add(entry)
    return entry
