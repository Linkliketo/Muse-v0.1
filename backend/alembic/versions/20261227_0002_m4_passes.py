"""M4 schema: pass_batches, passes, pass_redemptions, entitlements, quota_usage_daily, email_subscriptions, audit_logs (MySQL 5.7.44).

Revision ID: 20261227_0002
Revises: 20261227_0001
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "20261227_0002"
down_revision: str | Sequence[str] | None = "20261227_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUIDType = sa.String(36).with_variant(
    mysql.CHAR(36, charset="ascii", collation="ascii_bin"), "mysql"
)
UTCDateTime = sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")
TABLE_OPTS = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}


def upgrade() -> None:
    op.create_table(
        "pass_batches",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("batch_name", sa.String(length=100), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("ticket_type", sa.String(length=32), nullable=False),
        sa.Column("scope_type", sa.String(length=32), nullable=False),
        sa.Column("allowed_targets", sa.JSON(), nullable=False),
        sa.Column("duration_hours", sa.Integer(), nullable=False),
        sa.Column("is_unlimited_quota", sa.Boolean(), nullable=False),
        sa.Column("max_concurrency", sa.Integer(), nullable=False),
        sa.Column("quota_config", sa.JSON(), nullable=True),
        sa.Column("is_canary_allowed", sa.Boolean(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("redeem_deadline_at", UTCDateTime, nullable=True),
        sa.Column("created_by", UUIDType, nullable=False),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_pass_batches"),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name="fk_pass_batches_created_by", ondelete="RESTRICT"
        ),
        sa.CheckConstraint("ticket_type IN ('tide_pass','swell_pass')", name="ck_pass_batches_ticket_type"),
        sa.CheckConstraint("scope_type IN ('restricted','unrestricted')", name="ck_pass_batches_scope_type"),
        sa.CheckConstraint(
            "ticket_type <> 'tide_pass' OR (duration_hours IS NOT NULL AND duration_hours > 0 AND duration_hours <= 8760)",
            name="ck_pass_batches_tide_duration",
        ),
        **TABLE_OPTS,
    )
    op.create_index("idx_pass_batches_ticket_type", "pass_batches", ["ticket_type"], unique=False)
    op.create_index("idx_pass_batches_created_at", "pass_batches", ["created_at"], unique=False)

    op.create_table(
        "passes",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("pass_batch_id", UUIDType, nullable=False),
        sa.Column("ticket_type", sa.String(length=32), nullable=False),
        sa.Column("pass_hash", sa.String(length=64), nullable=False),
        sa.Column("masked_pass", sa.String(length=64), nullable=False),
        sa.Column("scope_type", sa.String(length=32), nullable=False),
        sa.Column("allowed_targets", sa.JSON(), nullable=False),
        sa.Column("duration_hours", sa.Integer(), nullable=False),
        sa.Column("redeem_deadline_at", UTCDateTime, nullable=True),
        sa.Column("max_activations", sa.Integer(), nullable=False),
        sa.Column("activated_count", sa.Integer(), nullable=False),
        sa.Column("is_unlimited_quota", sa.Boolean(), nullable=False),
        sa.Column("max_concurrency", sa.Integer(), nullable=False),
        sa.Column("quota_config", sa.JSON(), nullable=True),
        sa.Column("is_canary_allowed", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_passes"),
        sa.UniqueConstraint("pass_hash", name="uk_passes_pass_hash"),
        sa.ForeignKeyConstraint(
            ["pass_batch_id"], ["pass_batches.id"], name="fk_passes_pass_batch_id", ondelete="RESTRICT"
        ),
        sa.CheckConstraint("ticket_type IN ('tide_pass','swell_pass')", name="ck_passes_ticket_type"),
        sa.CheckConstraint("scope_type IN ('restricted','unrestricted')", name="ck_passes_scope_type"),
        sa.CheckConstraint(
            "status IN ('unused','partial','used','revoked','expired')", name="ck_passes_status"
        ),
        sa.CheckConstraint(
            "ticket_type <> 'tide_pass' OR (duration_hours IS NOT NULL AND duration_hours > 0 AND duration_hours <= 8760)",
            name="ck_passes_tide_duration",
        ),
        sa.CheckConstraint("max_activations >= 1", name="ck_passes_max_activations"),
        sa.CheckConstraint("activated_count >= 0", name="ck_passes_activated_count"),
        **TABLE_OPTS,
    )
    op.create_index("idx_passes_pass_batch_id", "passes", ["pass_batch_id"], unique=False)
    op.create_index("idx_passes_status", "passes", ["status"], unique=False)
    op.create_index("idx_passes_ticket_type", "passes", ["ticket_type"], unique=False)

    op.create_table(
        "pass_redemptions",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("pass_id", UUIDType, nullable=False),
        sa.Column("user_id", UUIDType, nullable=False),
        sa.Column("entitlement_id", UUIDType, nullable=False),
        sa.Column("idempotency_key", UUIDType, nullable=False),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_pass_redemptions"),
        sa.UniqueConstraint("pass_id", "user_id", name="uk_pass_redemptions_pass_user"),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uk_pass_redemptions_user_idem"),
        sa.ForeignKeyConstraint(
            ["pass_id"], ["passes.id"], name="fk_pass_redemptions_pass_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_pass_redemptions_user_id", ondelete="CASCADE"
        ),
        **TABLE_OPTS,
    )
    op.create_index("idx_pass_redemptions_pass_id", "pass_redemptions", ["pass_id"], unique=False)
    op.create_index("idx_pass_redemptions_user_id", "pass_redemptions", ["user_id"], unique=False)
    op.create_index(
        "idx_pass_redemptions_entitlement_id", "pass_redemptions", ["entitlement_id"], unique=False
    )

    op.create_table(
        "entitlements",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("user_id", UUIDType, nullable=False),
        sa.Column("redemption_id", UUIDType, nullable=True),
        sa.Column("ticket_type", sa.String(length=32), nullable=False),
        sa.Column("is_unlimited_quota", sa.Boolean(), nullable=False),
        sa.Column("max_concurrency", sa.Integer(), nullable=False),
        sa.Column("scope_type", sa.String(length=32), nullable=False),
        sa.Column("allowed_targets", sa.JSON(), nullable=False),
        sa.Column("quota_config", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("starts_at", UTCDateTime, nullable=False),
        sa.Column("expires_at", UTCDateTime, nullable=False),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_entitlements"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_entitlements_user_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["redemption_id"],
            ["pass_redemptions.id"],
            name="fk_entitlements_redemption_id",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint("ticket_type IN ('tide_pass','swell_pass')", name="ck_entitlements_ticket_type"),
        sa.CheckConstraint("scope_type IN ('restricted','unrestricted')", name="ck_entitlements_scope_type"),
        sa.CheckConstraint("status IN ('active','revoked')", name="ck_entitlements_status"),
        sa.CheckConstraint("max_concurrency >= 1", name="ck_entitlements_max_concurrency"),
        **TABLE_OPTS,
    )
    op.create_index("idx_entitlements_user_exp", "entitlements", ["user_id", "expires_at"], unique=False)
    op.create_index("idx_entitlements_redemption_id", "entitlements", ["redemption_id"], unique=False)
    op.create_index("idx_entitlements_status", "entitlements", ["status"], unique=False)

    op.create_table(
        "quota_usage_daily",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("user_id", UUIDType, nullable=True),
        sa.Column("guest_session_id", UUIDType, nullable=True),
        sa.Column("subject_ip", sa.String(length=64), nullable=True),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("turns_used", sa.Integer(), nullable=False),
        sa.Column("video_seconds_used", sa.Integer(), nullable=False),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.Column("updated_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_quota_usage_daily"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_quota_usage_daily_user_id", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("user_id", "usage_date", name="uk_quota_usage_daily_user_date"),
        sa.UniqueConstraint("guest_session_id", "usage_date", name="uk_quota_usage_daily_guest_date"),
        sa.UniqueConstraint("subject_ip", "usage_date", name="uk_quota_usage_daily_ip_date"),
        sa.CheckConstraint("turns_used >= 0", name="ck_quota_usage_daily_turns_used"),
        sa.CheckConstraint("video_seconds_used >= 0", name="ck_quota_usage_daily_video_seconds_used"),
        **TABLE_OPTS,
    )
    op.create_index(
        "idx_quota_usage_daily_usage_date", "quota_usage_daily", ["usage_date"], unique=False
    )

    op.create_table(
        "email_subscriptions",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("series_slug", sa.String(length=64), nullable=False),
        sa.Column("locale", sa.String(length=16), nullable=False),
        sa.Column("unsubscribe_token", sa.String(length=64), nullable=False),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_email_subscriptions"),
        sa.UniqueConstraint("email", "series_slug", name="uk_email_subscriptions_email_series"),
        sa.UniqueConstraint("unsubscribe_token", name="uk_email_subscriptions_unsubscribe_token"),
        sa.ForeignKeyConstraint(
            ["series_slug"],
            ["model_series.slug"],
            name="fk_email_subscriptions_series_slug",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("locale IN ('zh-CN','en-US')", name="ck_email_subscriptions_locale"),
        **TABLE_OPTS,
    )
    op.create_index(
        "idx_email_subscriptions_series_slug", "email_subscriptions", ["series_slug"], unique=False
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("admin_user_id", UUIDType, nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_id", UUIDType, nullable=True),
        sa.Column("before_json", sa.JSON(), nullable=True),
        sa.Column("after_json", sa.JSON(), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
        sa.ForeignKeyConstraint(
            ["admin_user_id"],
            ["users.id"],
            name="fk_audit_logs_admin_user_id",
            ondelete="RESTRICT",
        ),
        **TABLE_OPTS,
    )
    op.create_index("idx_audit_logs_admin_user_id", "audit_logs", ["admin_user_id"], unique=False)
    op.create_index("idx_audit_logs_target", "audit_logs", ["target_type", "target_id"], unique=False)
    op.create_index("idx_audit_logs_created_at", "audit_logs", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("email_subscriptions")
    op.drop_table("quota_usage_daily")
    op.drop_table("entitlements")
    op.drop_table("pass_redemptions")
    op.drop_table("passes")
    op.drop_table("pass_batches")
