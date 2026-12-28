"""Pass plaintext encryption at rest (Fernet key derived from env; never logged)."""

from __future__ import annotations

import base64
import hashlib
import logging

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings

logger = logging.getLogger(__name__)
_warned_derived = False


def _fernet(settings: Settings) -> Fernet:
    global _warned_derived
    seed = (settings.pass_encryption_key or "").strip()
    if not seed:
        if not _warned_derived:
            logger.warning(
                "PASS_ENCRYPTION_KEY is not set; deriving pass encryption key from JWT secret"
            )
            _warned_derived = True
        seed = settings.jwt_secret_key
    if not seed:
        raise RuntimeError("no pass encryption key configured")
    key = base64.urlsafe_b64encode(hashlib.sha256(seed.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_pass_plain(settings: Settings, plain: str) -> str:
    return _fernet(settings).encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt_pass_plain(settings: Settings, token: str) -> str:
    try:
        return _fernet(settings).decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeError) as exc:
        raise ValueError("stored pass ciphertext cannot be decrypted") from exc
