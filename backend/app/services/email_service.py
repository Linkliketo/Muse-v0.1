"""Pluggable email sender: stub (dev/tests), SMTP via aiosmtplib (production).

Secrets (SMTP_AUTH_CODE etc.) are read only from Settings/env and are never
logged or returned. Logs never include email bodies, verification codes or
pass plaintext.
"""

from __future__ import annotations

import asyncio
import logging
from email.message import EmailMessage
from email.utils import formataddr
from typing import Protocol

import aiosmtplib

from app.core.config import Settings

logger = logging.getLogger(__name__)

HARD_TIMEOUT_SECONDS = 10.0
NON_COMMERCIAL_LINE = "这是 Sentiluna 非商业科研预览（Non-commercial research preview），不涉及任何支付或充值。"
NON_COMMERCIAL_LINE_EN = "Non-commercial research preview only; no payment or recharge is involved."


class EmailSendError(Exception):
    """Raised when an email cannot be delivered (credentials/config errors included)."""


class EmailSender(Protocol):
    async def send(self, *, to: str, subject: str, body: str) -> None: ...


class StubEmailSender:
    """Development/test stub: logs only recipient/subject, never body/code/plaintext."""

    async def send(self, *, to: str, subject: str, body: str) -> None:
        logger.info("email stub accepted message to=%s subject=%s (body omitted)", to, subject)


class FailingEmailSender:
    """Used when EMAIL_SENDER is misconfigured: fails closed with EMAIL_SEND_FAILED."""

    async def send(self, *, to: str, subject: str, body: str) -> None:
        logger.warning("email sender is misconfigured (EMAIL_SENDER must be stub or smtp)")
        raise EmailSendError("email sender is not configured")


class SmtpEmailSender:
    def __init__(self, settings: Settings) -> None:
        self._host = settings.smtp_host
        self._port = settings.smtp_port
        self._use_ssl = settings.smtp_use_ssl
        self._username = settings.smtp_username
        self._auth_code = settings.smtp_auth_code
        self._from = settings.smtp_from or settings.smtp_username
        self._from_name = settings.smtp_from_name
        self._timeout = min(max(float(settings.smtp_timeout_seconds), 0.1), HARD_TIMEOUT_SECONDS)

    async def send(self, *, to: str, subject: str, body: str) -> None:
        if not (self._host and self._port and self._username and self._auth_code and self._from):
            logger.warning("smtp sender is missing required configuration")
            raise EmailSendError("smtp configuration incomplete")
        message = EmailMessage()
        message["From"] = formataddr((self._from_name, self._from))
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        try:
            async with asyncio.timeout(self._timeout):
                await aiosmtplib.send(
                    message,
                    hostname=self._host,
                    port=self._port,
                    use_tls=self._use_ssl,
                    start_tls=(not self._use_ssl and self._port == 587),
                    username=self._username,
                    password=self._auth_code,
                    timeout=self._timeout,
                )
        except Exception as exc:  # noqa: BLE001 - never leak SMTP details/credentials
            logger.warning("smtp send failed: %s", type(exc).__name__)
            raise EmailSendError("email delivery failed") from exc


def build_email_sender(settings: Settings) -> EmailSender:
    kind = (settings.email_sender or "").strip().lower()
    if kind == "stub":
        return StubEmailSender()
    if kind == "smtp":
        return SmtpEmailSender(settings)
    logger.warning("unknown EMAIL_SENDER value; using failing sender")
    return FailingEmailSender()


def build_verification_email(*, code: str, purpose: str) -> tuple[str, str]:
    action = "注册" if purpose == "register" else "重置密码"
    subject = "Sentiluna Muse 邮箱验证码 / Verification code"
    body = (
        "您好，\n\n"
        f"您正在 Sentiluna Muse 进行{action}操作。\n"
        f"验证码 / Code: {code}\n\n"
        "验证码 10 分钟内有效，仅可使用一次；请勿转发给他人。\n"
        f"{NON_COMMERCIAL_LINE}\n"
        f"{NON_COMMERCIAL_LINE_EN}\n\n"
        "Sentiluna Muse\n"
    )
    return subject, body


def build_grant_email(
    *, plain: str, masked: str, duration_hours: int, invite_url: str
) -> tuple[str, str]:
    subject = "Sentiluna Muse 通行票发放 / Your Pass"
    body = (
        "您好，\n\n"
        "您的通行票申请已通过审核，通行票已发放至本邮箱。\n\n"
        f"通行票 / Pass: {plain}\n"
        f"掩码 / Masked: {masked}\n"
        f"有效期：激活后 {duration_hours} 小时内有效\n"
        f"激活链接 / Redeem: {invite_url}\n\n"
        "请妥善保管，不要转发；每个账号对同一通行票仅可激活一次。\n"
        f"{NON_COMMERCIAL_LINE}\n"
        f"{NON_COMMERCIAL_LINE_EN}\n\n"
        "Sentiluna Muse\n"
    )
    return subject, body
