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
CONTACT_EMAIL = "link@cug.edu.cn"
GROUP_SIGNATURE = "CUG刘袁缘课题组 · 中国地质大学"
BRAND_NAME = "Sentiluna · Muse"


class EmailSendError(Exception):
    """Raised when an email cannot be delivered (credentials/config errors included)."""


class EmailSender(Protocol):
    async def send(
        self, *, to: str, subject: str, body: str, html_body: str | None = None
    ) -> None: ...


class StubEmailSender:
    """Development/test stub: logs only recipient/subject, never body/code/plaintext."""

    async def send(
        self, *, to: str, subject: str, body: str, html_body: str | None = None
    ) -> None:
        logger.info("email stub accepted message to=%s subject=%s (body omitted)", to, subject)


class FailingEmailSender:
    """Used when EMAIL_SENDER is misconfigured: fails closed with EMAIL_SEND_FAILED."""

    async def send(
        self, *, to: str, subject: str, body: str, html_body: str | None = None
    ) -> None:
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

    async def send(
        self, *, to: str, subject: str, body: str, html_body: str | None = None
    ) -> None:
        if not (self._host and self._port and self._username and self._auth_code and self._from):
            logger.warning("smtp sender is missing required configuration")
            raise EmailSendError("smtp configuration incomplete")
        message = EmailMessage()
        message["From"] = formataddr((self._from_name, self._from))
        message["To"] = to
        message["Subject"] = subject
        # multipart/alternative: plain text fallback first, HTML alternative second.
        message.set_content(body)
        if html_body:
            message.add_alternative(html_body, subtype="html")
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


def build_verification_email(*, code: str, purpose: str) -> tuple[str, str, str]:
    """Return (subject, plain_text_body, html_body) for a 4-digit verification code.

    Subject format is fixed: ``Sentiluna Muse 邮箱验证码：{4-digit code}``.
    HTML is QQ-mail friendly: table layout + inline CSS only, no images/fonts/JS.
    """
    if purpose == "register":
        purpose_zh = "注册 Sentiluna Muse"
        purpose_en = "registering your Sentiluna Muse account"
        action_line = "您正在注册 Sentiluna Muse 账号，请使用以下验证码完成注册。"
    else:
        purpose_zh = "重置密码"
        purpose_en = "resetting your password"
        action_line = "您正在重置 Sentiluna Muse 账号密码，请使用以下验证码完成操作。"
    subject = f"Sentiluna Muse 邮箱验证码：{code}"

    plain_body = (
        "您好，\n\n"
        f"{action_line}\n"
        f"此验证码用于{purpose_zh} / This code is for {purpose_en}.\n\n"
        f"验证码 / Code: {code}\n\n"
        "10 分钟内有效，仅可使用一次；请勿转发给他人。\n"
        "如果不是您本人操作，请忽略此邮件。\n\n"
        f"{NON_COMMERCIAL_LINE}\n"
        f"{NON_COMMERCIAL_LINE_EN}\n"
        f"{GROUP_SIGNATURE}\n"
        f"联系邮箱 / Contact: {CONTACT_EMAIL}\n\n"
        f"{BRAND_NAME}\n"
    )

    html_body = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{subject}</title>
</head>
<body style="margin:0;padding:0;background-color:#F6F7FB;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;background-color:#F6F7FB;margin:0;padding:24px 12px;">
  <tr>
    <td align="center" style="padding:0;">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:560px;background-color:#FFFFFF;border-radius:16px;border:1px solid #ECE7F2;">
        <tr>
          <td style="background-color:#FCE5EF;border-radius:16px 16px 0 0;padding:20px 28px;font-family:Arial,'Helvetica Neue','PingFang SC','Microsoft YaHei',sans-serif;font-size:20px;line-height:28px;font-weight:700;color:#1F2430;letter-spacing:0.02em;">
            {BRAND_NAME}
          </td>
        </tr>
        <tr>
          <td style="padding:28px 28px 8px 28px;font-family:Arial,'Helvetica Neue','PingFang SC','Microsoft YaHei',sans-serif;color:#1F2430;">
            <p style="margin:0 0 10px 0;font-size:18px;line-height:28px;font-weight:700;color:#1F2430;">邮箱验证码 / Verification Code</p>
            <p style="margin:0 0 20px 0;font-size:14px;line-height:22px;color:#3A4252;">{action_line}<br>此验证码用于{purpose_zh} / This code is for {purpose_en}.</p>
          </td>
        </tr>
        <tr>
          <td align="center" style="padding:0 28px;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;background-color:#E4EEFF;border-radius:12px;">
              <tr>
                <td align="center" style="padding:24px 16px;font-family:Consolas,'Courier New',monospace;font-size:40px;line-height:48px;font-weight:700;letter-spacing:0.3em;color:#141A26;text-align:center;">{code}</td>
              </tr>
            </table>
          </td>
        </tr>
        <tr>
          <td style="padding:20px 28px 0 28px;font-family:Arial,'Helvetica Neue','PingFang SC','Microsoft YaHei',sans-serif;color:#1F2430;">
            <p style="margin:0 0 8px 0;font-size:14px;line-height:22px;font-weight:700;color:#1F2430;">10 分钟内有效 · 仅可使用一次 · 请勿转发</p>
            <p style="margin:0 0 16px 0;font-size:12px;line-height:18px;color:#4A5262;">Valid for 10 minutes · Single use only · Do not forward</p>
            <p style="margin:0 0 18px 0;font-size:12px;line-height:18px;color:#4A5262;">如果不是您本人操作，请忽略此邮件 / If you did not request this, please ignore this email.</p>
          </td>
        </tr>
        <tr>
          <td style="padding:0 28px 20px 28px;font-family:Arial,'Helvetica Neue','PingFang SC','Microsoft YaHei',sans-serif;">
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;background-color:#FAF7FB;border-radius:10px;">
              <tr>
                <td style="padding:14px 16px;font-family:Arial,'Helvetica Neue','PingFang SC','Microsoft YaHei',sans-serif;font-size:12px;line-height:18px;color:#3A4252;">
                  Sentiluna 非商业科研预览 · Non-commercial research preview<br>
                  {GROUP_SIGNATURE}
                </td>
              </tr>
            </table>
          </td>
        </tr>
        <tr>
          <td style="padding:0 28px 24px 28px;font-family:Arial,'Helvetica Neue','PingFang SC','Microsoft YaHei',sans-serif;font-size:12px;line-height:18px;color:#4A5262;">
            <div style="border-top:1px solid #ECE7F2;padding-top:14px;">
              联系邮箱 / Contact: <a href="mailto:{CONTACT_EMAIL}" style="color:#1F4FA3;text-decoration:underline;">{CONTACT_EMAIL}</a>
            </div>
          </td>
        </tr>
      </table>
    </td>
  </tr>
</table>
</body>
</html>"""
    return subject, plain_body, html_body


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
        f"{NON_COMMERCIAL_LINE_EN}\n"
        f"{GROUP_SIGNATURE}\n"
        f"联系邮箱 / Contact: {CONTACT_EMAIL}\n\n"
        f"{BRAND_NAME}\n"
    )
    return subject, body
