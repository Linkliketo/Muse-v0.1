"""M5 email verification code, registration, password reset and sender security tests."""

from __future__ import annotations

import logging

import httpx
from fastapi import FastAPI
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.security import hash_refresh_token
from app.models.entities import AuthSession, User
from app.services.email_code_service import _code_hmac, _code_key
from app.services.email_service import EmailSendError, StubEmailSender
from tests.helpers import (
    FakeRedis,
    RecordingEmailSender,
    clear_email_cooldown,
    register_user,
    request_email_code,
)


def _sender(client: httpx.AsyncClient) -> RecordingEmailSender:
    return client._transport.app.state.email_sender


def _redis(client: httpx.AsyncClient) -> FakeRedis:
    return client._transport.app.state.resources.redis_cache


async def test_email_code_send_register_and_single_use(api_client: httpx.AsyncClient) -> None:
    email = "ec-register@example.com"
    response = await api_client.post(
        "/api/v1/auth/email-code", json={"email": email, "purpose": "register"}
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data == {"is_sent": True, "expires_in_seconds": 600}
    assert len(_sender(api_client).messages_to(email)) == 1
    message = _sender(api_client).messages_to(email)[0]
    code = _sender(api_client).latest_code(email)
    assert len(code) == 4 and 1000 <= int(code) <= 9999
    assert message["subject"] == f"Sentiluna Muse 邮箱验证码：{code}"
    assert "Non-commercial research preview" in message["body"]
    assert "non-commercial" in message["body"].lower()
    assert "用于注册 Sentiluna Muse" in message["body"]
    assert "CUG刘袁缘课题组" in message["body"]
    assert "link@cug.edu.cn" in message["body"]
    html = message["html_body"]
    assert html
    assert f"font-size:40px" in html and "letter-spacing:0.3em" in html
    assert code in html
    assert "用于注册 Sentiluna Muse" in html
    assert "10 分钟内有效" in html and "仅可使用一次" in html and "请勿转发" in html
    assert "Sentiluna · Muse" in html
    assert "#FCE5EF" in html and "#E4EEFF" in html
    assert "CUG刘袁缘课题组" in html
    assert "mailto:link@cug.edu.cn" in html
    assert "非商业科研预览" in html
    assert "<script" not in html.lower() and "<img" not in html.lower()
    assert "http://" not in html and "https://" not in html
    assert code not in str(data)

    # Redis stores only a keyed HMAC hash, never the plaintext code.
    settings: Settings = api_client._transport.app.state.settings
    stored = await _redis(api_client).get(_code_key("register", email))
    assert stored == _code_hmac(settings, "register", email, code)
    assert stored != code
    assert len(stored) == 64

    bad = await api_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Passw0rd123", "email_code": "0000"},
    )
    assert bad.status_code == 400
    assert bad.json()["code"] == "AUTH_CODE_INVALID"

    ok = await api_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Passw0rd123", "email_code": code},
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["data"]["user"]["email"] == email

    # Code is single-use / deleted after success.
    replay = await api_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Passw0rd123", "email_code": code},
    )
    assert replay.status_code == 400
    assert replay.json()["code"] in ("AUTH_CODE_INVALID", "AUTH_CODE_EXPIRED")


async def test_email_code_attempt_limit_and_resend(
    api_client: httpx.AsyncClient,
) -> None:
    email = "ec-attempts@example.com"
    _resp, code = await request_email_code(api_client, email, "register")
    for _ in range(5):
        wrong = await api_client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": "Passw0rd123", "email_code": "0000"},
        )
        assert wrong.status_code == 400
        assert wrong.json()["code"] == "AUTH_CODE_INVALID"
    after_lock = await api_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Passw0rd123", "email_code": code},
    )
    assert after_lock.status_code == 400
    assert after_lock.json()["code"] in ("AUTH_CODE_INVALID", "AUTH_CODE_EXPIRED")

    # Resend (after clearing cooldown in test) issues a fresh working code.
    await clear_email_cooldown(api_client, email)
    _resp2, code2 = await request_email_code(api_client, email, "register")
    ok = await api_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Passw0rd123", "email_code": code2},
    )
    assert ok.status_code == 201, ok.text


async def test_email_code_expired_when_missing(api_client: httpx.AsyncClient) -> None:
    email = "ec-expired@example.com"
    _resp, code = await request_email_code(api_client, email, "register")
    await _redis(api_client).delete(_code_key("register", email))
    response = await api_client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Passw0rd123", "email_code": code},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "AUTH_CODE_EXPIRED"


async def test_email_code_send_limits_cooldown_hourly_and_ip(
    api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    settings: Settings = api_app.state.settings
    email = "ec-limit@example.com"
    first = await api_client.post(
        "/api/v1/auth/email-code", json={"email": email, "purpose": "register"}
    )
    assert first.status_code == 200
    second = await api_client.post(
        "/api/v1/auth/email-code", json={"email": email, "purpose": "register"}
    )
    assert second.status_code == 429
    assert second.json()["code"] == "AUTH_RATE_LIMITED"
    assert second.headers.get("retry-after")

    # Hourly limit with cooldown disabled.
    settings.email_code_send_cooldown_seconds = 0
    settings.email_code_hourly_limit = 2
    other = "ec-hourly@example.com"
    for _ in range(2):
        ok = await api_client.post(
            "/api/v1/auth/email-code", json={"email": other, "purpose": "register"}
        )
        assert ok.status_code == 200
    blocked = await api_client.post(
        "/api/v1/auth/email-code", json={"email": other, "purpose": "register"}
    )
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "AUTH_RATE_LIMITED"
    assert blocked.headers.get("retry-after")


async def test_email_code_ip_limit(
    api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    settings: Settings = api_app.state.settings
    settings.email_code_send_cooldown_seconds = 0
    settings.email_code_hourly_limit = 100
    settings.email_code_ip_limit_per_hour = 1
    first = await api_client.post(
        "/api/v1/auth/email-code", json={"email": "ip1@example.com", "purpose": "register"}
    )
    assert first.status_code == 200
    second = await api_client.post(
        "/api/v1/auth/email-code", json={"email": "ip2@example.com", "purpose": "register"}
    )
    assert second.status_code == 429
    assert second.json()["code"] == "AUTH_RATE_LIMITED"


async def test_email_code_send_failure_and_anti_enumeration(
    api_client: httpx.AsyncClient,
) -> None:
    existing_email = "ec-existing@example.com"
    await register_user(api_client, email=existing_email)
    sender = _sender(api_client)
    await clear_email_cooldown(api_client, existing_email, "password_reset")
    await clear_email_cooldown(api_client, "ec-unknown@example.com", "password_reset")

    # Both existing and unknown emails get the same unified 200 response and both send email.
    messages_before = len(sender.messages)
    r1 = await api_client.post(
        "/api/v1/auth/password-reset/request", json={"email": existing_email}
    )
    r2 = await api_client.post(
        "/api/v1/auth/password-reset/request", json={"email": "ec-unknown@example.com"}
    )
    assert r1.status_code == r2.status_code == 200
    assert r1.json()["data"] == r2.json()["data"] == {
        "is_sent": True,
        "expires_in_seconds": 600,
    }
    assert len(sender.messages) == messages_before + 2

    # SMTP failure yields identical 503 for both existing and unknown addresses.
    sender.fail_always = True
    await clear_email_cooldown(api_client, existing_email, "password_reset")
    await clear_email_cooldown(api_client, "ec-unknown2@example.com", "password_reset")
    f1 = await api_client.post(
        "/api/v1/auth/password-reset/request", json={"email": existing_email}
    )
    f2 = await api_client.post(
        "/api/v1/auth/password-reset/request", json={"email": "ec-unknown2@example.com"}
    )
    assert f1.status_code == f2.status_code == 503
    assert f1.json()["code"] == f2.json()["code"] == "EMAIL_SEND_FAILED"
    assert "test-auth-code-placeholder" not in f1.text
    sender.fail_always = False

    # Failed send does not leave a usable code behind.
    assert await _redis(api_client).get(_code_key("password_reset", existing_email)) is None

    # Register email-code also always sends for existing vs new (same status/data).
    await clear_email_cooldown(api_client, existing_email, "register")
    await clear_email_cooldown(api_client, "ec-brandnew@example.com", "register")
    e1 = await api_client.post(
        "/api/v1/auth/email-code", json={"email": existing_email, "purpose": "register"}
    )
    e2 = await api_client.post(
        "/api/v1/auth/email-code", json={"email": "ec-brandnew@example.com", "purpose": "register"}
    )
    assert e1.status_code == e2.status_code == 200
    assert e1.json()["data"] == e2.json()["data"]


async def test_password_reset_flow_revokes_all_refresh_sessions(
    api_client: httpx.AsyncClient, db_session
) -> None:
    headers, data = await register_user(api_client, email="reset-flow@example.com")
    user_id = data["user"]["id"]
    refresh_token = data["refresh_token"]
    assert await db_session.scalar(
        select(func.count())
        .select_from(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    ) == 1

    # Request reset code (unified 200) and read code from recording sender.
    request = await api_client.post(
        "/api/v1/auth/password-reset/request", json={"email": "reset-flow@example.com"}
    )
    assert request.status_code == 200
    code = _sender(api_client).latest_code("reset-flow@example.com")
    reset_mail = _sender(api_client).messages_to("reset-flow@example.com")[-1]
    assert reset_mail["subject"] == f"Sentiluna Muse 邮箱验证码：{code}"
    assert "用于重置密码" in reset_mail["body"]
    assert "用于重置密码" in reset_mail["html_body"]
    assert reset_mail["html_body"]

    wrong = await api_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "reset-flow@example.com", "code": "0000", "new_password": "NewPassw0rd456"},
    )
    assert wrong.status_code == 400
    assert wrong.json()["code"] == "AUTH_CODE_INVALID"

    weak = await api_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "reset-flow@example.com", "code": code, "new_password": "onlyletters"},
    )
    assert weak.status_code == 422

    ok = await api_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "reset-flow@example.com", "code": code, "new_password": "NewPassw0rd456"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["data"] == {"is_reset": True}

    # Code is single-use.
    reuse = await api_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "reset-flow@example.com", "code": code, "new_password": "AnotherPass123"},
    )
    assert reuse.status_code == 400
    assert reuse.json()["code"] in ("AUTH_CODE_INVALID", "AUTH_CODE_EXPIRED")

    old_login = await api_client.post(
        "/api/v1/auth/login", json={"email": "reset-flow@example.com", "password": "Passw0rd123"}
    )
    assert old_login.status_code == 401
    new_login = await api_client.post(
        "/api/v1/auth/login", json={"email": "reset-flow@example.com", "password": "NewPassw0rd456"}
    )
    assert new_login.status_code == 200

    # All refresh tokens issued before reset are revoked.
    old_refresh = await api_client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh_token}
    )
    assert old_refresh.status_code == 401
    assert old_refresh.json()["code"] == "AUTH_TOKEN_INVALID"
    active = await db_session.scalar(
        select(func.count())
        .select_from(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    )
    # Only the session created by new_login above remains active.
    assert active == 1
    stored = await db_session.scalar(
        select(AuthSession).where(
            AuthSession.refresh_token_hash == hash_refresh_token(refresh_token)
        )
    )
    assert stored is not None and stored.revoked_at is not None


async def test_password_reset_unknown_email_returns_unified_invalid_code(
    api_client: httpx.AsyncClient, db_session
) -> None:
    email = "reset-unknown@example.com"
    request = await api_client.post(
        "/api/v1/auth/password-reset/request", json={"email": email}
    )
    assert request.status_code == 200
    code = _sender(api_client).latest_code(email)
    confirm = await api_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": email, "code": code, "new_password": "NewPassw0rd456"},
    )
    assert confirm.status_code == 400
    assert confirm.json()["code"] == "AUTH_CODE_INVALID"
    assert "user" not in confirm.json()["message"].lower()
    assert await db_session.scalar(select(User).where(User.email == email)) is None


class BrokenRedis:
    def __getattr__(self, name):
        async def _boom(*args, **kwargs):
            raise RuntimeError("redis down")

        return _boom

    async def aclose(self) -> None:
        return None


async def test_verification_services_fail_closed_when_redis_down(
    api_client: httpx.AsyncClient, api_app: FastAPI
) -> None:
    headers, data = await register_user(api_client, email="failclosed@example.com")
    _resp, code = await request_email_code(api_client, "fc-new@example.com", "register")
    settings: Settings = api_app.state.settings
    settings.rate_limit_enabled = False
    api_app.state.resources.redis_cache = BrokenRedis()

    send = await api_client.post(
        "/api/v1/auth/email-code",
        json={"email": "fc-another@example.com", "purpose": "register"},
    )
    assert send.status_code == 503
    assert send.json()["code"] == "EMAIL_SEND_FAILED"

    register = await api_client.post(
        "/api/v1/auth/register",
        json={"email": "fc-new@example.com", "password": "Passw0rd123", "email_code": code},
    )
    assert register.status_code == 503
    assert register.json()["code"] == "INTERNAL_ERROR"

    confirm = await api_client.post(
        "/api/v1/auth/password-reset/confirm",
        json={
            "email": "failclosed@example.com",
            "code": "1234",
            "new_password": "NewPassw0rd456",
        },
    )
    assert confirm.status_code == 503
    assert data["user"]["email"] == "failclosed@example.com"
    assert headers


async def test_stub_sender_never_logs_code_or_body(caplog) -> None:
    caplog.set_level(logging.INFO)
    sender = StubEmailSender()
    await sender.send(
        to="stub@example.com",
        subject="验证码",
        body="验证码 / Code: 9876; request body secret",
    )
    text = caplog.text
    assert "9876" not in text
    assert "request body secret" not in text
    assert "stub@example.com" in text


async def test_email_sender_failure_does_not_raise_error_body(
    api_client: httpx.AsyncClient,
) -> None:
    sender = _sender(api_client)
    original = EmailSendError

    async def boom(**kwargs):
        raise original("smtp secret detail")

    sender.send = boom  # type: ignore[method-assign]
    response = await api_client.post(
        "/api/v1/auth/email-code",
        json={"email": "senderboom@example.com", "purpose": "register"},
    )
    assert response.status_code == 503
    assert response.json()["code"] == "EMAIL_SEND_FAILED"
    assert "secret detail" not in response.text
