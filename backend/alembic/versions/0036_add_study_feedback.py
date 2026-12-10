"""add the optional participant feedback channel

Revision ID: 0036_add_study_feedback
Revises: 0035_add_server_settings
Create Date: 2026-12-10 00:00:00.000000

Additive only.

* ``studies.allow_diary_feedback`` -- opt-in flag, default false, so no study
  starts offering the entry without a deliberate choice.
* ``study_feedback`` -- one row per submitted message. Deliberately unlinked:
  no participant id, IP, user agent or cookie. ``client_uuid`` is a random id
  for one submission, which makes a retry after a lost response idempotent.
  The context columns are coarse buckets, not exact diary values.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0036_add_study_feedback"
down_revision = "0035_add_server_settings"
branch_labels = None
depends_on = None

TABLE = "study_feedback"


def upgrade() -> None:
    op.add_column(
        "studies",
        sa.Column(
            "allow_diary_feedback",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )

    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "study_id",
            sa.Integer(),
            sa.ForeignKey("studies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("client_uuid", sa.String(length=36), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=32), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False),
        sa.Column("viewport_class", sa.String(length=8), nullable=True),
        sa.Column("entries_bucket", sa.String(length=16), nullable=True),
        sa.Column("language", sa.String(length=8), nullable=True),
        sa.Column("app_version", sa.String(length=32), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "study_id", "client_uuid", name="uq_study_feedback_client_uuid"
        ),
    )
    op.create_index(
        "ix_study_feedback_study_received",
        TABLE,
        ["study_id", "received_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_study_feedback_study_received", table_name=TABLE)
    op.drop_table(TABLE)
    op.drop_column("studies", "allow_diary_feedback")
