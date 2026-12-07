"""record when a participant opened an external task

Revision ID: 0034_add_external_task_launch
Revises: 0033_add_admin_auth_failures
Create Date: 2026-12-07 00:00:00.000000

Additive only.

The tasks page used to show an unconfirmed task exactly like one that was never
opened, so a participant who came back without a callback had no way to tell
"waiting for the provider" from "not started yet". ``launched_at`` is written by
the launch redirect and lets the payload render that middle state. It is a hint
for the participant, not a confirmation: only the provider confirms a task.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0034_add_external_task_launch"
down_revision = "0033_add_admin_auth_failures"
branch_labels = None
depends_on = None

TABLE = "study_external_task_assignments"
COLUMN = "launched_at"


def upgrade() -> None:
    op.add_column(
        TABLE,
        sa.Column(COLUMN, sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column(TABLE, COLUMN)
