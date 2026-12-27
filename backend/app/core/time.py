"""UTC time helpers.

MySQL 5.7 DATETIME(6) does not store timezone offsets: we persist naive UTC
datetimes and attach UTC (``+00:00``) when serialising API responses.
"""

from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    """Current UTC time as naive datetime (for DATETIME(6) columns)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def as_utc(value: datetime | None) -> datetime | None:
    """Attach UTC tzinfo to naive DB datetimes for API serialisation."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
