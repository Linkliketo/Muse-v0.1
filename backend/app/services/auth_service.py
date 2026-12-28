"""Authentication service: register / login / refresh with JWT + DB refresh sessions."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.ids import new_uuid
from app.core.security import (
    ACCESS_TOKEN_TYPE,
    REFRESH_TOKEN_TYPE,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_refresh_token,
    refresh_token_matches,
    verify_password,
)
from app.core.time import as_utc, utcnow
from app.core.validation import validate_user_role, validate_user_status
from app.models.entities import AuthSession, User
from app.schemas.auth import AuthResponse, TokenPair, UserOut


def user_to_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        nickname=user.nickname,
        role=user.role,  # type: ignore[arg-type]
        status=user.status,  # type: ignore[arg-type]
        preferred_locale=user.preferred_locale,  # type: ignore[arg-type]
        preferred_theme=user.preferred_theme,  # type: ignore[arg-type]
        created_at=as_utc(user.created_at),
    )


async def _issue_tokens(
    db: AsyncSession,
    user: User,
    settings: Settings,
    *,
    ip: str | None,
    user_agent: str | None,
) -> TokenPair:
    session_id = new_uuid()
    now = utcnow()
    expires_at = now + timedelta(days=settings.jwt_refresh_token_expire_days)
    refresh_token, refresh_expires_in = create_refresh_token(
        user.id, session_id, settings, expires_at
    )
    access_token, access_expires_in = create_access_token(user.id, user.role, settings)

    auth_session = AuthSession(
        id=session_id,
        user_id=user.id,
        refresh_token_hash=hash_refresh_token(refresh_token),
        user_agent=(user_agent or "")[:255] or None,
        ip=(ip or "")[:64] or None,
        expires_at=expires_at,
        revoked_at=None,
        created_at=now,
    )
    db.add(auth_session)
    return TokenPair(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        access_token_expires_in_seconds=access_expires_in,
        refresh_token_expires_in_seconds=refresh_expires_in,
    )


async def register_user(
    db: AsyncSession,
    settings: Settings,
    *,
    email: str,
    password: str,
    nickname: str | None,
    ip: str | None,
    user_agent: str | None,
) -> AuthResponse:
    normalized_email = email.strip().lower()
    existing = await db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise AppError(409, ErrorCode.AUTH_EMAIL_TAKEN, "email is already registered")

    role = validate_user_role("user")
    status = validate_user_status("active")
    now = utcnow()
    user = User(
        id=new_uuid(),
        email=normalized_email,
        password_hash=await hash_password(password),
        nickname=nickname,
        role=role,
        status=status,
        preferred_locale="zh-CN",
        preferred_theme="light",
        quota_override=None,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    try:
        await db.flush()
        tokens = await _issue_tokens(db, user, settings, ip=ip, user_agent=user_agent)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(409, ErrorCode.AUTH_EMAIL_TAKEN, "email is already registered") from exc

    return AuthResponse(**tokens.model_dump(), user=user_to_out(user))


async def login_user(
    db: AsyncSession,
    settings: Settings,
    *,
    email: str,
    password: str,
    ip: str | None,
    user_agent: str | None,
) -> AuthResponse:
    normalized_email = email.strip().lower()
    user = await db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not await verify_password(user.password_hash, password):
        raise AppError(401, ErrorCode.AUTH_INVALID_CREDENTIALS, "invalid email or password")
    if user.status != "active":
        raise AppError(403, ErrorCode.AUTH_FORBIDDEN, "account is disabled")

    tokens = await _issue_tokens(db, user, settings, ip=ip, user_agent=user_agent)
    await db.commit()
    return AuthResponse(**tokens.model_dump(), user=user_to_out(user))


async def refresh_tokens(
    db: AsyncSession,
    settings: Settings,
    *,
    refresh_token: str,
    ip: str | None,
    user_agent: str | None,
) -> TokenPair:
    payload = decode_token(refresh_token, REFRESH_TOKEN_TYPE, settings)
    session_id = payload.get("sid")
    if not isinstance(session_id, str) or not session_id:
        raise AppError(401, ErrorCode.AUTH_TOKEN_INVALID, "invalid refresh token")

    auth_session = await db.get(AuthSession, session_id)
    if auth_session is None or auth_session.revoked_at is not None:
        raise AppError(401, ErrorCode.AUTH_TOKEN_INVALID, "refresh session is not active")
    if auth_session.expires_at <= utcnow():
        raise AppError(401, ErrorCode.AUTH_TOKEN_EXPIRED, "refresh session has expired")
    if not refresh_token_matches(refresh_token, auth_session.refresh_token_hash):
        raise AppError(401, ErrorCode.AUTH_TOKEN_INVALID, "invalid refresh token")

    user = await db.get(User, auth_session.user_id)
    if user is None:
        raise AppError(401, ErrorCode.AUTH_TOKEN_INVALID, "invalid refresh token")
    if user.status != "active":
        raise AppError(403, ErrorCode.AUTH_FORBIDDEN, "account is disabled")

    auth_session.revoked_at = utcnow()
    tokens = await _issue_tokens(
        db,
        user,
        settings,
        ip=ip or auth_session.ip,
        user_agent=user_agent or auth_session.user_agent,
    )
    await db.commit()
    return tokens


__all__ = [
    "ACCESS_TOKEN_TYPE",
    "REFRESH_TOKEN_TYPE",
    "login_user",
    "refresh_tokens",
    "register_user",
    "user_to_out",
]


async def reset_password(
    db: AsyncSession, *, email: str, new_password: str
) -> bool:
    """Update password hash and revoke ALL refresh sessions. Returns False if user missing."""
    normalized_email = email.strip().lower()
    user = await db.scalar(select(User).where(User.email == normalized_email))
    if user is None:
        return False
    now = utcnow()
    user.password_hash = await hash_password(new_password)
    user.updated_at = now
    await db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await db.commit()
    return True
