"""M1 core schema: users, auth_sessions, model_series, model_versions, persona_profiles, media_assets, voice_consent_challenges, sessions (MySQL 5.7.44).

Revision ID: 20261227_0001
Revises:
Create Date: 2026-12-27
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

from app.core.seed import MUSE_MODEL_SEED, SERIES_SEED

revision: str = "20261227_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUIDType = sa.String(36).with_variant(
    mysql.CHAR(36, charset="ascii", collation="ascii_bin"), "mysql"
)
UTCDateTime = sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")
TABLE_OPTS = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("nickname", sa.String(length=64), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("preferred_locale", sa.String(length=16), nullable=False),
        sa.Column("preferred_theme", sa.String(length=16), nullable=False),
        sa.Column("quota_override", sa.JSON(), nullable=True),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.Column("updated_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uk_users_email"),
        sa.CheckConstraint("role IN ('admin', 'user')", name="ck_users_role"),
        sa.CheckConstraint("status IN ('active', 'banned')", name="ck_users_status"),
        **TABLE_OPTS,
    )
    op.create_index("idx_users_created_at", "users", ["created_at"], unique=False)

    op.create_table(
        "auth_sessions",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("user_id", UUIDType, nullable=False),
        sa.Column("refresh_token_hash", sa.String(length=64), nullable=False),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("expires_at", UTCDateTime, nullable=False),
        sa.Column("revoked_at", UTCDateTime, nullable=True),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_auth_sessions"),
        sa.UniqueConstraint("refresh_token_hash", name="uk_auth_sessions_refresh_token_hash"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_auth_sessions_user_id", ondelete="CASCADE"
        ),
        **TABLE_OPTS,
    )
    op.create_index("idx_auth_sessions_user_id", "auth_sessions", ["user_id"], unique=False)
    op.create_index("idx_auth_sessions_expires_at", "auth_sessions", ["expires_at"], unique=False)

    op.create_table(
        "model_series",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name_zh", sa.String(length=64), nullable=False),
        sa.Column("name_en", sa.String(length=64), nullable=False),
        sa.Column("tagline_zh", sa.String(length=255), nullable=False),
        sa.Column("tagline_en", sa.String(length=255), nullable=False),
        sa.Column("color_start", sa.String(length=16), nullable=False),
        sa.Column("color_end", sa.String(length=16), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("featured_version_id", UUIDType, nullable=True),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.Column("updated_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_model_series"),
        sa.UniqueConstraint("slug", name="uk_model_series_slug"),
        **TABLE_OPTS,
    )
    op.create_index("idx_model_series_sort_order", "model_series", ["sort_order"], unique=False)

    op.create_table(
        "model_versions",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("series_id", UUIDType, nullable=False),
        sa.Column("model_key", sa.String(length=64), nullable=False),
        sa.Column("version_tag", sa.String(length=32), nullable=False),
        sa.Column("tier", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("access_type", sa.String(length=32), nullable=False),
        sa.Column("is_guest_allowed", sa.Boolean(), nullable=False),
        sa.Column("free_guest_quota", sa.JSON(), nullable=True),
        sa.Column("free_user_quota", sa.JSON(), nullable=True),
        sa.Column("default_quota_config", sa.JSON(), nullable=True),
        sa.Column("display_name_zh", sa.String(length=128), nullable=False),
        sa.Column("display_name_en", sa.String(length=128), nullable=False),
        sa.Column("description_zh", sa.Text(), nullable=True),
        sa.Column("description_en", sa.Text(), nullable=True),
        sa.Column("interaction_mode", sa.String(length=32), nullable=False),
        sa.Column("delivery_types", sa.JSON(), nullable=False),
        sa.Column("input_modalities", sa.JSON(), nullable=False),
        sa.Column("output_modalities", sa.JSON(), nullable=False),
        sa.Column("output_video_mode", sa.String(length=32), nullable=True),
        sa.Column("provider_type", sa.String(length=32), nullable=False),
        sa.Column("adapter_type", sa.String(length=32), nullable=False),
        sa.Column("render_mode", sa.String(length=32), nullable=False),
        sa.Column("is_zh_supported", sa.Boolean(), nullable=False),
        sa.Column("is_download_allowed", sa.Boolean(), nullable=False),
        sa.Column("is_mock", sa.Boolean(), nullable=False),
        sa.Column("engine_config", sa.JSON(), nullable=True),
        sa.Column("request_timeout_ms", sa.JSON(), nullable=True),
        sa.Column("inference_backend_id", UUIDType, nullable=True),
        sa.Column("scheduled_publish_at", UTCDateTime, nullable=True),
        sa.Column("published_at", UTCDateTime, nullable=True),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.Column("updated_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_model_versions"),
        sa.UniqueConstraint("model_key", "version_tag", name="uk_model_versions_model_key_version_tag"),
        sa.ForeignKeyConstraint(
            ["series_id"], ["model_series.id"], name="fk_model_versions_series_id", ondelete="RESTRICT"
        ),
        sa.CheckConstraint(
            "status IN ('draft','internal','canary','trial','released','maintenance','archived')",
            name="ck_model_versions_status",
        ),
        sa.CheckConstraint("access_type IN ('free','pass_required')", name="ck_model_versions_access_type"),
        sa.CheckConstraint("interaction_mode IN ('voice_direct','cascade')", name="ck_model_versions_interaction_mode"),
        sa.CheckConstraint("output_video_mode IN ('2d_video')", name="ck_model_versions_output_video_mode"),
        sa.CheckConstraint("render_mode IN ('video_mp4')", name="ck_model_versions_render_mode"),
        sa.CheckConstraint("adapter_type IN ('video_mp4','mock')", name="ck_model_versions_adapter_type"),
        sa.CheckConstraint("provider_type IN ('in_house','external_open_source')", name="ck_model_versions_provider_type"),
        **TABLE_OPTS,
    )
    op.create_index("idx_model_versions_series_id", "model_versions", ["series_id"], unique=False)
    op.create_index("idx_model_versions_status", "model_versions", ["status"], unique=False)

    op.create_foreign_key(
        "fk_model_series_featured_version_id",
        "model_series",
        "model_versions",
        ["featured_version_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "persona_profiles",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("user_id", UUIDType, nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("portrait_file_key", sa.String(length=255), nullable=False),
        sa.Column("ref_audio_file_key", sa.String(length=255), nullable=False),
        sa.Column("is_voice_consent_verified", sa.Boolean(), nullable=False),
        sa.Column("voice_consent_at", UTCDateTime, nullable=True),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.Column("updated_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_persona_profiles"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_persona_profiles_user_id", ondelete="CASCADE"
        ),
        **TABLE_OPTS,
    )
    op.create_index("idx_persona_profiles_user_id", "persona_profiles", ["user_id"], unique=False)
    op.create_index("idx_persona_profiles_created_at", "persona_profiles", ["created_at"], unique=False)

    op.create_table(
        "media_assets",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("user_id", UUIDType, nullable=False),
        sa.Column("persona_profile_id", UUIDType, nullable=True),
        sa.Column("asset_type", sa.String(length=32), nullable=False),
        sa.Column("file_key", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_media_assets"),
        sa.UniqueConstraint("file_key", name="uk_media_assets_file_key"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_media_assets_user_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["persona_profile_id"],
            ["persona_profiles.id"],
            name="fk_media_assets_persona_profile_id",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "asset_type IN ('portrait','ref_audio','turn_audio','turn_video')",
            name="ck_media_assets_asset_type",
        ),
        **TABLE_OPTS,
    )
    op.create_index("idx_media_assets_user_id", "media_assets", ["user_id"], unique=False)
    op.create_index(
        "idx_media_assets_persona_profile_id", "media_assets", ["persona_profile_id"], unique=False
    )

    op.create_table(
        "voice_consent_challenges",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("persona_profile_id", UUIDType, nullable=False),
        sa.Column("user_id", UUIDType, nullable=False),
        sa.Column("challenge_text", sa.String(length=255), nullable=False),
        sa.Column("code_digits", sa.String(length=4), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
        sa.Column("expires_at", UTCDateTime, nullable=False),
        sa.Column("consumed_at", UTCDateTime, nullable=True),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_voice_consent_challenges"),
        sa.ForeignKeyConstraint(
            ["persona_profile_id"],
            ["persona_profiles.id"],
            name="fk_voice_consent_challenges_persona_profile_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_voice_consent_challenges_user_id",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status IN ('pending','verified','failed','expired')",
            name="ck_voice_consent_challenges_status",
        ),
        sa.CheckConstraint("failed_attempts >= 0", name="ck_voice_consent_challenges_failed_attempts"),
        **TABLE_OPTS,
    )
    op.create_index(
        "idx_voice_consent_challenges_persona_profile_id",
        "voice_consent_challenges",
        ["persona_profile_id"],
        unique=False,
    )
    op.create_index(
        "idx_voice_consent_challenges_user_id",
        "voice_consent_challenges",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "idx_voice_consent_challenges_expires_at",
        "voice_consent_challenges",
        ["expires_at"],
        unique=False,
    )

    op.create_table(
        "sessions",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("user_id", UUIDType, nullable=False),
        sa.Column("persona_profile_id", UUIDType, nullable=False),
        sa.Column("model_version_id", UUIDType, nullable=True),
        sa.Column("interaction_mode", sa.String(length=32), nullable=False),
        sa.Column("delivery_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("worker_session_id", sa.String(length=64), nullable=True),
        sa.Column("locale", sa.String(length=16), nullable=False),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.Column("updated_at", UTCDateTime, nullable=False),
        sa.Column("closed_at", UTCDateTime, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_sessions"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_sessions_user_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["persona_profile_id"],
            ["persona_profiles.id"],
            name="fk_sessions_persona_profile_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["model_version_id"],
            ["model_versions.id"],
            name="fk_sessions_model_version_id",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "interaction_mode IN ('voice_direct','cascade')", name="ck_sessions_interaction_mode"
        ),
        sa.CheckConstraint(
            "delivery_type IN ('realtime_stream','turn_mp4')", name="ck_sessions_delivery_type"
        ),
        sa.CheckConstraint(
            "status IN ('created','active','closed','failed')", name="ck_sessions_status"
        ),
        **TABLE_OPTS,
    )
    op.create_index("idx_sessions_user_id", "sessions", ["user_id"], unique=False)
    op.create_index(
        "idx_sessions_persona_profile_id", "sessions", ["persona_profile_id"], unique=False
    )

    _seed_models()


def _seed_models() -> None:
    """Insert the 5 series and the Muse v0.1 model (JSON columns passed as JSON text)."""
    now = datetime.utcnow()
    series_table = sa.table(
        "model_series",
        sa.column("id", sa.String(36)),
        sa.column("slug", sa.String(64)),
        sa.column("name_zh", sa.String(64)),
        sa.column("name_en", sa.String(64)),
        sa.column("tagline_zh", sa.String(255)),
        sa.column("tagline_en", sa.String(255)),
        sa.column("color_start", sa.String(16)),
        sa.column("color_end", sa.String(16)),
        sa.column("sort_order", sa.Integer),
        sa.column("featured_version_id", sa.String(36)),
        sa.column("created_at", sa.DateTime),
        sa.column("updated_at", sa.DateTime),
    )
    op.bulk_insert(
        series_table,
        [
            {
                **item,
                "featured_version_id": None,
                "created_at": now,
                "updated_at": now,
            }
            for item in SERIES_SEED
        ],
    )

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

    def _json_text(value):
        return None if value is None else json.dumps(value, ensure_ascii=False)

    row = dict(MUSE_MODEL_SEED)
    for key in (
        "free_guest_quota",
        "free_user_quota",
        "default_quota_config",
        "delivery_types",
        "input_modalities",
        "output_modalities",
        "engine_config",
        "request_timeout_ms",
    ):
        row[key] = _json_text(row.get(key))
    row["created_at"] = now
    row["updated_at"] = now
    op.bulk_insert(model_table, [row])

    op.execute(
        sa.text(
            "UPDATE model_series SET featured_version_id = :version_id WHERE slug = 'muse'"
        ).bindparams(version_id=MUSE_MODEL_SEED["id"])
    )


def downgrade() -> None:
    op.drop_table("sessions")
    op.drop_table("voice_consent_challenges")
    op.drop_table("media_assets")
    op.drop_table("persona_profiles")
    op.drop_constraint(
        "fk_model_series_featured_version_id", "model_series", type_="foreignkey"
    )
    op.drop_table("model_versions")
    op.drop_table("model_series")
    op.drop_table("auth_sessions")
    op.drop_table("users")
