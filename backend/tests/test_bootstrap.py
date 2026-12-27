"""Startup bootstrap admin tests (env-driven, idempotent, email validated)."""

from __future__ import annotations

from sqlalchemy import func, select

from app.core.config import Settings
from app.models.entities import User
from app.services.bootstrap_service import ensure_bootstrap_admin
from tests.helpers import register_user


async def test_bootstrap_admin_creates_once_and_can_login(
    api_client, db_session, api_settings: Settings
) -> None:
    api_settings.bootstrap_admin_email = "Root.Admin@Example.com"
    api_settings.bootstrap_admin_password = "BootAdmin2026"

    created = await ensure_bootstrap_admin(db_session, api_settings)
    assert created == "root.admin@example.com"
    user = await db_session.scalar(select(User).where(User.email == "root.admin@example.com"))
    assert user is not None
    assert user.role == "admin"
    assert user.status == "active"
    assert "BootAdmin2026" not in user.password_hash

    # Idempotent: second call does nothing (does not reset password or duplicate).
    again = await ensure_bootstrap_admin(db_session, api_settings)
    assert again is None
    count = await db_session.scalar(
        select(func.count()).select_from(User).where(User.email == "root.admin@example.com")
    )
    assert count == 1

    login = await api_client.post(
        "/api/v1/auth/login",
        json={"email": "root.admin@example.com", "password": "BootAdmin2026"},
    )
    assert login.status_code == 200
    assert login.json()["data"]["user"]["role"] == "admin"


async def test_bootstrap_admin_rejects_invalid_email_and_weak_password(
    api_client, db_session, api_settings: Settings
) -> None:
    api_settings.bootstrap_admin_email = "admin@example.local"
    api_settings.bootstrap_admin_password = "BootAdmin2026"
    assert await ensure_bootstrap_admin(db_session, api_settings) is None
    assert (
        await db_session.scalar(select(User).where(User.email == "admin@example.local"))
        is None
    )

    api_settings.bootstrap_admin_email = "valid-admin@example.com"
    api_settings.bootstrap_admin_password = "onlyletters"
    assert await ensure_bootstrap_admin(db_session, api_settings) is None
    assert (
        await db_session.scalar(select(User).where(User.email == "valid-admin@example.com"))
        is None
    )

    # Missing config is a silent no-op.
    api_settings.bootstrap_admin_email = ""
    api_settings.bootstrap_admin_password = ""
    assert await ensure_bootstrap_admin(db_session, api_settings) is None


async def test_bootstrap_admin_does_not_overwrite_existing_user(
    api_client, db_session, api_settings: Settings
) -> None:
    await register_user(api_client, email="existing@example.com", password="UserPass123")
    api_settings.bootstrap_admin_email = "existing@example.com"
    api_settings.bootstrap_admin_password = "BootAdmin2026"
    assert await ensure_bootstrap_admin(db_session, api_settings) is None
    user = await db_session.scalar(select(User).where(User.email == "existing@example.com"))
    assert user.role == "user"  # existing account untouched
    login_old = await api_client.post(
        "/api/v1/auth/login",
        json={"email": "existing@example.com", "password": "UserPass123"},
    )
    assert login_old.status_code == 200
