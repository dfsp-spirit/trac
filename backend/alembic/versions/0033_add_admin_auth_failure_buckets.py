"""add aggregated failed admin login counters for the dashboard

Revision ID: 0033_add_admin_auth_failure_buckets
Revises: 0032_drop_stress_time_left
Create Date: 2026-12-07 00:00:00.000000

Additive only.

The admin action audit is a rotating file, which an administrator without shell
access cannot read. This table holds the only thing the dashboard needs to warn
about failed logins: a per-minute count, split into attempts that named a
configured account and attempts that did not. No username, address or password is
stored, so the table stays small and an attacker cannot create a row per random
name. The dashboard reads the last 24 hours and the last 7 days and the app
purges buckets older than the retention window.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0033_add_admin_auth_failure_buckets"
down_revision = "0032_drop_stress_time_left"
branch_labels = None
depends_on = None

TABLE = "admin_auth_failure_buckets"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("window_start", "kind", name="uq_admin_auth_failure_bucket"),
        sa.CheckConstraint(
            "kind IN ('known_account', 'unknown_account')",
            name="ck_admin_auth_failure_kind",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_admin_auth_failure_attempts"),
    )
    op.create_index(
        "ix_admin_auth_failure_buckets_window_start",
        TABLE,
        ["window_start"],
    )


def downgrade() -> None:
    op.drop_index("ix_admin_auth_failure_buckets_window_start", table_name=TABLE)
    op.drop_table(TABLE)
