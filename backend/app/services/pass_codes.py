"""Pass plaintext code generation, normalization, masking and SHA-256 hashing."""

from __future__ import annotations

import hashlib
import secrets

from app.core.constants import (
    PASS_CODE_ALPHABET,
    PASS_CODE_GROUP_SIZE,
    PASS_CODE_GROUPS,
    PASS_CODE_PREFIX,
)


def generate_pass_plain() -> str:
    groups = [
        "".join(secrets.choice(PASS_CODE_ALPHABET) for _ in range(PASS_CODE_GROUP_SIZE))
        for _ in range(PASS_CODE_GROUPS)
    ]
    return PASS_CODE_PREFIX + "-".join(groups)


def normalize_pass_plain(value: str) -> str:
    return value.strip().upper()


def hash_pass_plain(value: str) -> str:
    return hashlib.sha256(normalize_pass_plain(value).encode("utf-8")).hexdigest()


def mask_pass_plain(value: str) -> str:
    normalized = normalize_pass_plain(value)
    parts = normalized.split("-")
    if len(parts) < 4:
        return "****"
    prefix = "-".join(parts[:2])
    groups = parts[2:]
    masked_groups = ["****" for _ in groups[:-1]] + [groups[-1]]
    return f"{prefix}-{'-'.join(masked_groups)}"
