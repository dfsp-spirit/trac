"""record who confirmed an external task

Revision ID: 0039_add_task_confirm_source
Revises: 0038_add_study_flow_timing
Create Date: 2026-12-11 00:00:00.000000

Additive only.

``is_confirmed`` alone cannot tell a provider callback from an administrator
advancing a participant after a failed callback. These nullable columns keep the
provenance without changing the participant-facing payload:

* ``confirmation_source`` -- ``"callback"`` for a provider confirmation,
  ``"admin"`` for a manual recovery. NULL for rows confirmed before this
  migration; they were all provider confirmations.
* ``confirmed_by`` -- the admin username for a manual confirmation, kept as an
  audit trace even if a late callback later upgrades the source.
* ``confirmation_note`` -- the optional reason an administrator entered.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0039_add_task_confirm_source"
down_revision = "0038_add_study_flow_timing"
branch_labels = None
depends_on = None

TABLE = "study_external_task_assignments"


def upgrade() -> None:
    op.add_column(
        TABLE,
        sa.Column("confirmation_source", sa.String(length=32), nullable=True),
    )
    op.add_column(
        TABLE,
        sa.Column("confirmed_by", sa.String(length=255), nullable=True),
    )
    op.add_column(
        TABLE,
        sa.Column("confirmation_note", sa.String(length=2048), nullable=True),
    )


def downgrade() -> None:
    op.drop_column(TABLE, "confirmation_note")
    op.drop_column(TABLE, "confirmed_by")
    op.drop_column(TABLE, "confirmation_source")
