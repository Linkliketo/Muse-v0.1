"""Startup bootstrap admin creation (idempotent, env-driven, email validated)."""

from __future__ import annotations

import logging

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.ids import new_uuid
from app.core.security import hash_password
from app.core.time import utcnow
from app.core.validation import validate_user_role, validate_user_status
from app.models.entities import User

logger = logging.getLogger(__name__)


def _validate_bootstrap_email(raw: str) -> str | None:
    try:
        # check_deliverability=False: accept reserved dev domains like example.com/.dev
        info = validate_email(raw.strip(), check_deliverability=False)
    except EmailNotValidError:
        return None
    return info.normalized.lower()


def _password_is_acceptable(password: str) -> bool:
    return (
        len(password) >= 8
        and any(ch.isalpha() for ch in password)
        and any(ch.isdigit() for ch in password)
    )


async def ensure_bootstrap_admin(db: AsyncSession, settings: Settings) -> str | None:
    """Create BOOTSTRAP_ADMIN_EMAIL as role=admin if it does not exist.

    Returns the normalized email when a new admin was created, else None.
    Never overwrites an existing account and never logs credentials.
    """
    raw_email = settings.bootstrap_admin_email.strip()
    password = settings.bootstrap_admin_password
    if not raw_email or not password:
        return None
    email = _validate_bootstrap_email(raw_email)
    if email is None:
        logger.warning("bootstrap admin skipped: BOOTSTRAP_ADMIN_EMAIL is not a valid email")
        return None
    if not _password_is_acceptable(password):
        logger.warning(
            "bootstrap admin skipped: BOOTSTRAP_ADMIN_PASSWORD must be 8+ chars with letters and digits"
        )
        return None

    existing = await db.scalar(select(User).where(User.email == email))
    if existing is not None:
        return None

    now = utcnow()
    user = User(
        id=new_uuid(),
        email=email,
        password_hash=await hash_password(password),
        nickname="Admin",
        role=validate_user_role("admin"),
        status=validate_user_status("active"),
        preferred_locale="zh-CN",
        preferred_theme="light",
        quota_override=None,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    await db.commit()
    logger.info("bootstrap admin created (email configured via environment)")
    return email
