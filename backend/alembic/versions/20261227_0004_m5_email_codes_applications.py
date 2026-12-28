"""M5 schema: passes encrypted plaintext + pass_applications + pass_grants (MySQL 5.7.44).

Revision ID: 20261227_0004
Revises: 20261227_0003
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "20261227_0004"
down_revision: str | Sequence[str] | None = "20261227_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUIDType = sa.String(36).with_variant(
    mysql.CHAR(36, charset="ascii", collation="ascii_bin"), "mysql"
)
UTCDateTime = sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")
TABLE_OPTS = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}


def upgrade() -> None:
    op.add_column("passes", sa.Column("pass_plain_encrypted", sa.Text(), nullable=True))

    op.create_table(
        "pass_applications",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("user_id", UUIDType, nullable=False),
        sa.Column("contact_email", sa.String(length=254), nullable=False),
        sa.Column("real_name", sa.String(length=64), nullable=False),
        sa.Column("organization", sa.String(length=128), nullable=False),
        sa.Column("department", sa.String(length=128), nullable=False),
        sa.Column("identity_type", sa.String(length=32), nullable=False),
        sa.Column("education_info", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("requested_series", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("review_note", sa.String(length=1000), nullable=True),
        sa.Column("delivery_mode", sa.String(length=32), nullable=True),
        sa.Column("reviewer_user_id", UUIDType, nullable=True),
        sa.Column("reviewed_at", UTCDateTime, nullable=True),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.Column("updated_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_pass_applications"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_pass_applications_user_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_user_id"],
            ["users.id"],
            name="fk_pass_applications_reviewer_user_id",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "identity_type IN ('student','teacher','researcher','other')",
            name="ck_pass_applications_identity_type",
        ),
        sa.CheckConstraint(
            "status IN ('pending','approved','rejected')", name="ck_pass_applications_status"
        ),
        sa.CheckConstraint(
            "delivery_mode IS NULL OR delivery_mode IN ('email','account')",
            name="ck_pass_applications_delivery_mode",
        ),
        **TABLE_OPTS,
    )
    op.create_index(
        "idx_pass_applications_user_id", "pass_applications", ["user_id", "created_at"], unique=False
    )
    op.create_index("idx_pass_applications_status", "pass_applications", ["status"], unique=False)
    op.create_index(
        "idx_pass_applications_created_at", "pass_applications", ["created_at"], unique=False
    )

    op.create_table(
        "pass_grants",
        sa.Column("id", UUIDType, nullable=False),
        sa.Column("application_id", UUIDType, nullable=False),
        sa.Column("pass_id", UUIDType, nullable=False),
        sa.Column("user_id", UUIDType, nullable=False),
        sa.Column("delivery_mode", sa.String(length=32), nullable=False),
        sa.Column("pass_plain_encrypted", sa.Text(), nullable=False),
        sa.Column("contact_email", sa.String(length=254), nullable=False),
        sa.Column("emailed_at", UTCDateTime, nullable=True),
        sa.Column("created_at", UTCDateTime, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_pass_grants"),
        sa.UniqueConstraint("application_id", name="uk_pass_grants_application_id"),
        sa.UniqueConstraint("pass_id", name="uk_pass_grants_pass_id"),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["pass_applications.id"],
            name="fk_pass_grants_application_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["pass_id"], ["passes.id"], name="fk_pass_grants_pass_id", ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_pass_grants_user_id", ondelete="CASCADE"
        ),
        sa.CheckConstraint(
            "delivery_mode IN ('email','account')", name="ck_pass_grants_delivery_mode"
        ),
        **TABLE_OPTS,
    )
    op.create_index("idx_pass_grants_user_id", "pass_grants", ["user_id"], unique=False)
    op.create_index("idx_pass_grants_created_at", "pass_grants", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_table("pass_grants")
    op.drop_table("pass_applications")
    op.drop_column("passes", "pass_plain_encrypted")
