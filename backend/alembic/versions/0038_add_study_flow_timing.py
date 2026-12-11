"""add explicit study-start and stage-entry timestamps

Revision ID: 0038_add_study_flow_timing
Revises: 0037_add_feedback_device
Create Date: 2026-12-11 00:00:00.000000

Additive only.

The study flow gains a welcome page with an explicit Start action, and the
statistics page needs to know when each stage was first entered:

* ``study_first_seen_at`` -- the first rendered stage (the welcome page for a
  new participant); the honest "link opened" time.
* ``study_started_at`` -- the explicit Start click. This is the value the stage
  resolver uses to stop showing the welcome page.
* ``consent_entered_at`` / ``instructions_entered_at`` -- first render of the
  optional stages, so their durations do not have to be guessed.
* ``diary_entered_at`` -- first render of the diary/activity page, which is the
  anchor for "time until the first activity".

Backfill: a participant who already has any flow state must not be sent back to
the welcome page after upgrading. ``study_started_at`` is therefore filled from
the earliest known existing signal (consent, instructions, first activity,
submission, skip). The stage order guarantees that this precedence is
chronological. The page-entry timestamps stay NULL for existing participants:
the past cannot be reconstructed, and a fabricated zero would corrupt the
timing averages. A roster row with no signal stays NULL and will see the
welcome page, which is the intended behaviour for someone who has not started.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0038_add_study_flow_timing"
down_revision = "0037_add_feedback_device"
branch_labels = None
depends_on = None

TABLE = "study_participants"
COLUMNS = (
    "study_first_seen_at",
    "study_started_at",
    "consent_entered_at",
    "instructions_entered_at",
    "diary_entered_at",
)


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column(
            TABLE,
            sa.Column(name, sa.DateTime(timezone=True), nullable=True),
        )

    participants = sa.table(
        TABLE,
        sa.column("id", sa.Integer),
        sa.column("study_id", sa.Integer),
        sa.column("participant_id", sa.String),
        sa.column("consent_decided_at", sa.DateTime(timezone=True)),
        sa.column("consent_given", sa.Boolean),
        sa.column("instructions_completed", sa.Boolean),
        sa.column("instructions_completed_at", sa.DateTime(timezone=True)),
        sa.column("study_submitted_at", sa.DateTime(timezone=True)),
        sa.column("skipped_at", sa.DateTime(timezone=True)),
        sa.column("study_started_at", sa.DateTime(timezone=True)),
    )
    activities = sa.table(
        "activities",
        sa.column("study_id", sa.Integer),
        sa.column("participant_id", sa.String),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    first_activity_at = (
        sa.select(sa.func.min(activities.c.created_at))
        .where(activities.c.study_id == participants.c.study_id)
        .where(activities.c.participant_id == participants.c.participant_id)
        .scalar_subquery()
    )
    has_activity = sa.exists(
        sa.select(sa.literal(1))
        .where(activities.c.study_id == participants.c.study_id)
        .where(activities.c.participant_id == participants.c.participant_id)
    )
    op.execute(
        sa.update(participants)
        .where(participants.c.study_started_at.is_(None))
        .where(
            sa.or_(
                participants.c.consent_decided_at.is_not(None),
                participants.c.instructions_completed_at.is_not(None),
                participants.c.instructions_completed == sa.true(),
                participants.c.study_submitted_at.is_not(None),
                participants.c.skipped_at.is_not(None),
                has_activity,
            )
        )
        .values(
            study_started_at=sa.func.coalesce(
                participants.c.consent_decided_at,
                participants.c.instructions_completed_at,
                first_activity_at,
                participants.c.study_submitted_at,
                participants.c.skipped_at,
            )
        )
    )


def downgrade() -> None:
    for name in reversed(COLUMNS):
        op.drop_column(TABLE, name)
