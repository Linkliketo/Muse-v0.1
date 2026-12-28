"""Education pass applications + admin review/grant (M5, PRD Ch8 extension)."""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.ids import new_uuid
from app.core.time import as_utc, utcnow
from app.models.entities import (
    Pass,
    PassApplication,
    PassGrant,
    PassRedemption,
    User,
)
from app.schemas.pass_applications import (
    AccountPassGrantOut,
    PassApplicationAdminOut,
    PassApplicationApproveRequest,
    PassApplicationCreateRequest,
    PassApplicationOut,
    PassGrantOut,
)
from app.services.audit_service import write_audit_log
from app.services.crypto_service import decrypt_pass_plain, encrypt_pass_plain
from app.services.email_service import EmailSender, build_grant_email

logger = logging.getLogger(__name__)
SMTP_HARD_TIMEOUT_SECONDS = 10.0


def _application_out(app_row: PassApplication) -> PassApplicationOut:
    return PassApplicationOut(
        id=app_row.id,
        user_id=app_row.user_id,
        contact_email=app_row.contact_email,
        real_name=app_row.real_name,
        organization=app_row.organization,
        department=app_row.department,
        identity_type=app_row.identity_type,
        education_info=app_row.education_info,
        reason=app_row.reason,
        requested_series=list(app_row.requested_series or []),
        status=app_row.status,
        review_note=app_row.review_note,
        delivery_mode=app_row.delivery_mode,
        reviewed_at=as_utc(app_row.reviewed_at),
        created_at=as_utc(app_row.created_at),
        updated_at=as_utc(app_row.updated_at),
    )


async def create_pass_application(
    db: AsyncSession, user: User, payload: PassApplicationCreateRequest
) -> PassApplicationOut:
    user_id = user.id
    # Serialize submissions per user via a user-row lock; the pending check uses
    # a locking read so it sees the latest committed row under REPEATABLE READ.
    await db.scalar(select(User).where(User.id == user_id).with_for_update())
    existing = await db.scalar(
        select(PassApplication)
        .where(
            PassApplication.user_id == user_id,
            PassApplication.status == "pending",
        )
        .with_for_update()
    )
    if existing is not None:
        raise AppError(
            409,
            ErrorCode.PASS_APPLICATION_PENDING,
            "you already have a pending pass application",
        )
    now = utcnow()
    row = PassApplication(
        id=new_uuid(),
        user_id=user_id,
        contact_email=str(payload.contact_email).strip().lower(),
        real_name=payload.real_name,
        organization=payload.organization,
        department=payload.department,
        identity_type=payload.identity_type,
        education_info=payload.education_info,
        reason=payload.reason,
        requested_series=list(payload.requested_series),
        status="pending",
        review_note=None,
        delivery_mode=None,
        reviewer_user_id=None,
        reviewed_at=None,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    await db.commit()
    return _application_out(row)


async def list_my_applications(db: AsyncSession, user: User) -> list[PassApplicationOut]:
    rows = (
        await db.scalars(
            select(PassApplication)
            .where(PassApplication.user_id == user.id)
            .order_by(PassApplication.created_at.desc())
        )
    ).all()
    return [_application_out(row) for row in rows]


async def list_admin_applications(
    db: AsyncSession, *, status: str | None = None
) -> list[PassApplicationAdminOut]:
    query = (
        select(PassApplication, User.email, User.nickname)
        .join(User, PassApplication.user_id == User.id)
        .order_by(PassApplication.created_at.desc())
    )
    if status:
        query = query.where(PassApplication.status == status)
    rows = (await db.execute(query)).all()
    out: list[PassApplicationAdminOut] = []
    for app_row, user_email, user_nickname in rows:
        base = _application_out(app_row)
        out.append(
            PassApplicationAdminOut(
                **base.model_dump(),
                user_email=user_email,
                user_nickname=user_nickname,
            )
        )
    return out


async def _grant_status(
    db: AsyncSession, *, grant: PassGrant, pass_row: Pass, now
) -> tuple[str, object]:
    redemption = await db.scalar(
        select(PassRedemption).where(
            PassRedemption.pass_id == grant.pass_id,
            PassRedemption.user_id == grant.user_id,
        )
    )
    if pass_row.status == "revoked":
        status = "revoked"
    elif redemption is not None:
        status = "claimed"
    elif pass_row.redeem_deadline_at is not None and pass_row.redeem_deadline_at <= now:
        status = "expired"
    else:
        status = "unclaimed"
    claimed_at = as_utc(redemption.created_at) if redemption is not None else None
    return status, claimed_at


def _grant_fields(grant: PassGrant, pass_row: Pass, status: str, claimed_at) -> dict:
    return {
        "id": grant.id,
        "application_id": grant.application_id,
        "pass_id": grant.pass_id,
        "user_id": grant.user_id,
        "contact_email": grant.contact_email,
        "delivery_mode": grant.delivery_mode,
        "masked_pass": pass_row.masked_pass,
        "status": status,
        "emailed_at": as_utc(grant.emailed_at),
        "claimed_at": claimed_at,
        "created_at": as_utc(grant.created_at),
    }


async def approve_application(
    db: AsyncSession,
    settings: Settings,
    admin: User,
    application_id: str,
    payload: PassApplicationApproveRequest,
    *,
    sender: EmailSender,
    ip: str | None,
) -> PassGrantOut:
    now = utcnow()
    # Fixed lock order: application row first, then the pass row.
    app_row = await db.scalar(
        select(PassApplication)
        .where(PassApplication.id == str(application_id))
        .with_for_update()
    )
    if app_row is None:
        raise AppError(404, ErrorCode.RESOURCE_NOT_FOUND, "pass application not found")
    if app_row.status != "pending":
        raise AppError(
            409,
            ErrorCode.PASS_APPLICATION_NOT_PENDING,
            "pass application is no longer pending",
        )

    pass_row = await db.scalar(
        select(Pass).where(Pass.id == str(payload.pass_id)).with_for_update()
    )
    if pass_row is None:
        raise AppError(404, ErrorCode.PASS_NOT_FOUND, "pass not found")

    if (
        pass_row.status != "unused"
        or int(pass_row.activated_count) != 0
        or (pass_row.redeem_deadline_at is not None and pass_row.redeem_deadline_at <= now)
        or not pass_row.pass_plain_encrypted
    ):
        raise AppError(
            409,
            ErrorCode.PASS_GRANT_UNAVAILABLE,
            "pass is not an unused, unexpired, ungranted pass",
        )

    existing_grant = await db.scalar(
        select(PassGrant).where(PassGrant.pass_id == pass_row.id).with_for_update()
    )
    if existing_grant is not None:
        raise AppError(
            409, ErrorCode.PASS_GRANT_UNAVAILABLE, "pass has already been granted"
        )

    try:
        plain = decrypt_pass_plain(settings, pass_row.pass_plain_encrypted)
    except ValueError as exc:
        logger.warning("grant rejected: pass ciphertext unavailable for pass %s", pass_row.id)
        raise AppError(
            409,
            ErrorCode.PASS_GRANT_UNAVAILABLE,
            "pass cannot be granted (plaintext unavailable); generate a new pass",
        ) from exc

    grant = PassGrant(
        id=new_uuid(),
        application_id=app_row.id,
        pass_id=pass_row.id,
        user_id=app_row.user_id,
        delivery_mode=payload.delivery_mode,
        pass_plain_encrypted=encrypt_pass_plain(settings, plain),
        contact_email=app_row.contact_email,
        emailed_at=None,
        created_at=now,
    )
    app_row.status = "approved"
    app_row.review_note = payload.note
    app_row.delivery_mode = payload.delivery_mode
    app_row.reviewer_user_id = admin.id
    app_row.reviewed_at = now
    app_row.updated_at = now
    db.add(grant)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(
            409, ErrorCode.PASS_GRANT_UNAVAILABLE, "pass has already been granted"
        ) from exc

    emailed_at = None
    if payload.delivery_mode == "email":
        invite_url = f"{settings.public_web_base_url.rstrip('/')}/redeem?pass={plain}"
        subject, body = build_grant_email(
            plain=plain,
            masked=pass_row.masked_pass,
            duration_hours=int(pass_row.duration_hours),
            invite_url=invite_url,
        )
        timeout_s = min(max(float(settings.smtp_timeout_seconds), 0.1), SMTP_HARD_TIMEOUT_SECONDS)
        try:
            await asyncio.wait_for(
                sender.send(to=app_row.contact_email, subject=subject, body=body),
                timeout=timeout_s,
            )
        except Exception as exc:  # noqa: BLE001 - timeout/connection/config errors
            logger.warning("grant email failed, rolling back approval: %s", type(exc).__name__)
            await db.rollback()
            raise AppError(
                503,
                ErrorCode.EMAIL_SEND_FAILED,
                "email delivery failed; application remains pending, please retry",
            ) from exc
        emailed_at = utcnow()
        grant.emailed_at = emailed_at

    await write_audit_log(
        db,
        admin_user_id=admin.id,
        action="pass_application.approve",
        target_type="pass_application",
        target_id=app_row.id,
        before_json={"status": "pending"},
        after_json={
            "status": "approved",
            "delivery_mode": payload.delivery_mode,
            "pass_id": pass_row.id,
            "masked_pass": pass_row.masked_pass,
            "grant_id": grant.id,
            "note": payload.note,
        },
        reason=payload.note,
        ip=ip,
    )
    try:
        await db.commit()
    except Exception as exc:  # noqa: BLE001
        await db.rollback()
        logger.error("grant commit failed after approval flow: %s", type(exc).__name__)
        raise AppError(503, ErrorCode.INTERNAL_ERROR, "could not persist grant, please retry") from exc

    status, claimed_at = await _grant_status(db, grant=grant, pass_row=pass_row, now=now)
    return PassGrantOut(**_grant_fields(grant, pass_row, status, claimed_at))


async def reject_application(
    db: AsyncSession,
    admin: User,
    application_id: str,
    reason: str,
    *,
    ip: str | None,
) -> PassApplicationOut:
    now = utcnow()
    app_row = await db.scalar(
        select(PassApplication)
        .where(PassApplication.id == str(application_id))
        .with_for_update()
    )
    if app_row is None:
        raise AppError(404, ErrorCode.RESOURCE_NOT_FOUND, "pass application not found")
    if app_row.status != "pending":
        raise AppError(
            409,
            ErrorCode.PASS_APPLICATION_NOT_PENDING,
            "pass application is no longer pending",
        )
    app_row.status = "rejected"
    app_row.review_note = reason
    app_row.reviewer_user_id = admin.id
    app_row.reviewed_at = now
    app_row.updated_at = now
    await write_audit_log(
        db,
        admin_user_id=admin.id,
        action="pass_application.reject",
        target_type="pass_application",
        target_id=app_row.id,
        before_json={"status": "pending"},
        after_json={"status": "rejected", "reason": reason},
        reason=reason,
        ip=ip,
    )
    await db.commit()
    return _application_out(app_row)


async def get_account_grants(
    db: AsyncSession, settings: Settings, user: User
) -> list[AccountPassGrantOut]:
    now = utcnow()
    rows = (
        await db.execute(
            select(PassGrant, Pass)
            .join(Pass, PassGrant.pass_id == Pass.id)
            .where(PassGrant.user_id == user.id)
            .order_by(PassGrant.created_at.desc())
        )
    ).all()
    out: list[AccountPassGrantOut] = []
    for grant, pass_row in rows:
        status, claimed_at = await _grant_status(db, grant=grant, pass_row=pass_row, now=now)
        plain = None
        if grant.delivery_mode == "account" and status == "unclaimed":
            try:
                plain = decrypt_pass_plain(settings, grant.pass_plain_encrypted)
            except ValueError:
                logger.warning("account grant plaintext unavailable for grant %s", grant.id)
                plain = None
        fields = _grant_fields(grant, pass_row, status, claimed_at)
        out.append(AccountPassGrantOut(**fields, pass_plain=plain))
    return out
