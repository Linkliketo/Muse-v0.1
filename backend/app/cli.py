"""Small operational CLI: create/promote an admin account (credentials from args/env, never committed)."""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.core.ids import new_uuid
from app.core.security import hash_password
from app.core.time import utcnow
from app.core.validation import validate_user_role, validate_user_status
from app.models.entities import User
from app.resources import AppResources


def _validate_password(password: str) -> None:
    if len(password) < 8 or not any(c.isalpha() for c in password) or not any(
        c.isdigit() for c in password
    ):
        raise SystemExit("password must be 8+ chars and contain letters and digits")


async def _create_admin(email: str, password: str, nickname: str | None) -> None:
    _validate_password(password)
    settings = get_settings()
    resources = AppResources(settings)
    try:
        async with resources.session_factory() as db:
            normalized = email.strip().lower()
            user = await db.scalar(select(User).where(User.email == normalized))
            now = utcnow()
            if user is None:
                user = User(
                    id=new_uuid(),
                    email=normalized,
                    password_hash=await hash_password(password),
                    nickname=nickname,
                    role=validate_user_role("admin"),
                    status=validate_user_status("active"),
                    preferred_locale="zh-CN",
                    preferred_theme="light",
                    quota_override=None,
                    created_at=now,
                    updated_at=now,
                )
                db.add(user)
            else:
                user.role = validate_user_role("admin")
                user.status = validate_user_status("active")
                user.password_hash = await hash_password(password)
                if nickname:
                    user.nickname = nickname
                user.updated_at = now
            await db.commit()
            print(f"admin ready: {normalized} (role={user.role})")
    finally:
        await resources.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin", help="Create or promote an admin account")
    admin.add_argument("--email", required=True)
    admin.add_argument("--password", required=True)
    admin.add_argument("--nickname", default=None)
    args = parser.parse_args(argv)
    if args.command == "create-admin":
        asyncio.run(_create_admin(args.email, args.password, args.nickname))
    else:  # pragma: no cover
        parser.print_help()
        sys.exit(2)


if __name__ == "__main__":
    main()
