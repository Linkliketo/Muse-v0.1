"""SMTP sender unit tests (no real network; placeholder credentials only)."""

from __future__ import annotations

import asyncio
import logging

import aiosmtplib
import pytest

from app.core.config import Settings
from app.services.email_service import (
    EmailSendError,
    FailingEmailSender,
    SmtpEmailSender,
    StubEmailSender,
    build_email_sender,
    build_verification_email,
    build_grant_email,
)


def _settings(**overrides) -> Settings:
    base = dict(
        muse_env="test",
        email_sender="smtp",
        smtp_host="smtp.test",
        smtp_port=465,
        smtp_use_ssl=True,
        smtp_username="sender@test.example",
        smtp_auth_code="test-auth-code-placeholder",
        smtp_from="sender@test.example",
        smtp_from_name="Sentiluna Muse",
        smtp_timeout_seconds=1.0,
        bootstrap_admin_email="",
        bootstrap_admin_password="",
        jwt_secret_key="test-only-key",
        pass_encryption_key="test-only-pass-key",
    )
    base.update(overrides)
    return Settings(**base)


async def test_smtp_sender_builds_message_and_does_not_log_secret(monkeypatch, caplog) -> None:
    captured: dict = {}

    async def fake_send(message, **kwargs):
        captured["message"] = message
        captured["kwargs"] = kwargs

    monkeypatch.setattr(aiosmtplib, "send", fake_send)
    caplog.set_level(logging.INFO)
    sender = SmtpEmailSender(_settings())
    await sender.send(to="user@example.com", subject="主题", body="验证码 / Code: 1234")
    message = captured["message"]
    assert message["To"] == "user@example.com"
    assert message["Subject"] == "主题"
    assert "smtp.test" == captured["kwargs"]["hostname"]
    assert captured["kwargs"]["use_tls"] is True
    assert captured["kwargs"]["username"] == "sender@test.example"
    assert "1234" in message.get_content()
    assert "test-auth-code-placeholder" not in caplog.text


async def test_smtp_sender_failure_maps_to_email_send_error_without_secrets(
    monkeypatch, caplog
) -> None:
    async def boom(message, **kwargs):
        raise RuntimeError("auth failed password=test-auth-code-placeholder")

    monkeypatch.setattr(aiosmtplib, "send", boom)
    caplog.set_level(logging.INFO)
    sender = SmtpEmailSender(_settings())
    with pytest.raises(EmailSendError):
        await sender.send(to="user@example.com", subject="s", body="b")
    assert "test-auth-code-placeholder" not in caplog.text
    assert "auth failed" not in caplog.text


async def test_smtp_sender_hard_timeout(monkeypatch) -> None:
    async def slow(message, **kwargs):
        await asyncio.sleep(2)

    monkeypatch.setattr(aiosmtplib, "send", slow)
    sender = SmtpEmailSender(_settings(smtp_timeout_seconds=0.1))
    started = asyncio.get_running_loop().time()
    with pytest.raises(EmailSendError):
        await sender.send(to="user@example.com", subject="s", body="b")
    elapsed = asyncio.get_running_loop().time() - started
    assert elapsed < 1.0


async def test_smtp_sender_missing_config_fails_closed(caplog) -> None:
    caplog.set_level(logging.INFO)
    sender = SmtpEmailSender(_settings(smtp_auth_code=""))
    with pytest.raises(EmailSendError):
        await sender.send(to="user@example.com", subject="s", body="b")
    assert "missing required configuration" in caplog.text


def test_email_templates_and_sender_factory() -> None:
    subject, body = build_verification_email(code="4321", purpose="register")
    assert "4321" in body
    assert "10 分钟" in body
    assert "Non-commercial research preview" in body
    assert subject
    subject2, body2 = build_grant_email(
        plain="SL-MUSE-7K9P-2XQ8-M4RN",
        masked="SL-MUSE-****-****-M4RN",
        duration_hours=24,
        invite_url="https://muse.example/redeem?pass=SL-MUSE-7K9P-2XQ8-M4RN",
    )
    assert "SL-MUSE-7K9P-2XQ8-M4RN" in body2
    assert "24" in body2
    assert "Non-commercial research preview" in body2
    assert subject2

    assert isinstance(build_email_sender(_settings(email_sender="stub")), StubEmailSender)
    assert isinstance(build_email_sender(_settings(email_sender="smtp")), SmtpEmailSender)
    assert isinstance(build_email_sender(_settings(email_sender="weird")), FailingEmailSender)
    assert isinstance(StubEmailSender(), StubEmailSender)
