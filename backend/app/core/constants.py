"""Shared product constants (AI labeling, non-commercial notice, pass alphabet)."""

from __future__ import annotations

AI_GENERATED = True
NON_COMMERCIAL_NOTICE = "非商业科研预览 · Non-commercial research preview"

# Pass code alphabet for SL-MUSE-XXXX-XXXX-XXXX: excludes confusing 0/O/1/I/L.
PASS_CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
PASS_CODE_PREFIX = "SL-MUSE-"
PASS_CODE_GROUPS = 3
PASS_CODE_GROUP_SIZE = 4

SERIES_WHITELIST = ("mirror", "muse", "mind", "sense", "world")
IDENTITY_TYPES = ("student", "teacher", "researcher", "other")
