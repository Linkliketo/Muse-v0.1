"""MUSE-M4-04: publish all 5 Sentiluna series with released model versions (MySQL 5.7.44).

- Adds mirror-rivus, mind-rivus, sense-rivus, world-rivus (0.1.0, released, free,
  is_guest_allowed=true, is_download_allowed=false, is_mock=true placeholders).
- Promotes muse-rivus to status='released' (is_mock=false remains).
- Sets model_series.featured_version_id for all 5 series.

Revision ID: 20261227_0003
Revises: 20261227_0002
Create Date: 2026-12-27
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op

from app.core.seed import RELEASED_MODEL_SEEDS, SERIES_SEED, SERIES_MODEL_ID_BY_SLUG

revision: str = "20261227_0003"
down_revision: str | Sequence[str] | None = "20261227_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MUSE_MODEL_ID = "1232aafd-84aa-5a11-8eb6-15560a00fcbb"


def _json_text(value):
    return None if value is None else json.dumps(value, ensure_ascii=False)


def upgrade() -> None:
    now = datetime.utcnow()
    model_table = sa.table(
        "model_versions",
        sa.column("id", sa.String(36)),
        sa.column("series_id", sa.String(36)),
        sa.column("model_key", sa.String(64)),
        sa.column("version_tag", sa.String(32)),
        sa.column("tier", sa.String(32)),
        sa.column("status", sa.String(32)),
        sa.column("access_type", sa.String(32)),
        sa.column("is_guest_allowed", sa.Boolean),
        sa.column("free_guest_quota", sa.Text),
        sa.column("free_user_quota", sa.Text),
        sa.column("default_quota_config", sa.Text),
        sa.column("display_name_zh", sa.String(128)),
        sa.column("display_name_en", sa.String(128)),
        sa.column("description_zh", sa.Text),
        sa.column("description_en", sa.Text),
        sa.column("interaction_mode", sa.String(32)),
        sa.column("delivery_types", sa.Text),
        sa.column("input_modalities", sa.Text),
        sa.column("output_modalities", sa.Text),
        sa.column("output_video_mode", sa.String(32)),
        sa.column("provider_type", sa.String(32)),
        sa.column("adapter_type", sa.String(32)),
        sa.column("render_mode", sa.String(32)),
        sa.column("is_zh_supported", sa.Boolean),
        sa.column("is_download_allowed", sa.Boolean),
        sa.column("is_mock", sa.Boolean),
        sa.column("engine_config", sa.Text),
        sa.column("request_timeout_ms", sa.Text),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )
    json_fields = (
        "free_guest_quota",
        "free_user_quota",
        "default_quota_config",
        "delivery_types",
        "input_modalities",
        "output_modalities",
        "engine_config",
        "request_timeout_ms",
    )
    rows = []
    for seed in RELEASED_MODEL_SEEDS:
        if seed["id"] == MUSE_MODEL_ID:
            continue
        row = dict(seed)
        for key in json_fields:
            row[key] = _json_text(row.get(key))
        row["created_at"] = now
        row["updated_at"] = now
        rows.append(row)
    op.bulk_insert(model_table, rows)

    op.execute(
        sa.text(
            "UPDATE model_versions SET status = 'released', updated_at = :now WHERE id = :id"
        ).bindparams(now=now, id=MUSE_MODEL_ID)
    )
    for series in SERIES_SEED:
        op.execute(
            sa.text(
                "UPDATE model_series SET featured_version_id = :vid, updated_at = :now WHERE id = :sid"
            ).bindparams(
                vid=SERIES_MODEL_ID_BY_SLUG[series["slug"]], now=now, sid=series["id"]
            )
        )


def downgrade() -> None:
    now = datetime.utcnow()
    for seed in RELEASED_MODEL_SEEDS:
        if seed["id"] == MUSE_MODEL_ID:
            continue
        op.execute(
            sa.text("DELETE FROM model_versions WHERE id = :id").bindparams(id=seed["id"])
        )
        op.execute(
            sa.text(
                "UPDATE model_series SET featured_version_id = NULL, updated_at = :now WHERE id = :sid"
            ).bindparams(now=now, sid=seed["series_id"])
        )
    op.execute(
        sa.text(
            "UPDATE model_versions SET status = 'trial', updated_at = :now WHERE id = :id"
        ).bindparams(now=now, id=MUSE_MODEL_ID)
    )
    op.execute(
        sa.text(
            "UPDATE model_series SET featured_version_id = :vid, updated_at = :now WHERE slug = 'muse'"
        ).bindparams(vid=MUSE_MODEL_ID, now=now)
    )
