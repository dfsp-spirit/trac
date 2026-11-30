"""database-side integrity for the study settings and the retention purge

Revision ID: 0027_add_integrity_constraints
Revises: 0026_add_proxy_handoff_settings
Create Date: 2026-11-30 00:00:00.000000

Purely additive: three CHECK constraints and one index. No column, table or
value changes, so a database that is already at 0026 keeps every row.

The three rules already exist in Python - `timing.py` validates the time grid,
the import and runtime-settings paths validate the day window, and the skip
endpoint writes `skipped_at` and the reason together. Until now a script or a
manual UPDATE could still store a study the participant client cannot render, or
a participant row whose skip state cannot occur. After the 1.0 baseline the
database is the last line of defence for invariants like these, because the code
that owns them can change between releases while the stored data cannot.

Existing rows satisfy every constraint: `day_start_minutes` defaults to 0 and
was added by 0013, the time-grid columns default to 10/10 and were added by
0023, so no row was written before the parser enforced them. A database that was
edited by hand would make this migration fail, which is the intended outcome -
silently rewriting research data is not something a migration does.

`ux_events.received_at` gets its own index for the server-wide retention purge
(`tud ux-events purge` without `--study`), which filters on that column alone.
The existing indexes start with `study_id`, so none of them can serve it.
"""

from __future__ import annotations

from alembic import op


# revision identifiers, used by Alembic.
revision = "0027_add_integrity_constraints"
down_revision = "0026_add_proxy_handoff_settings"
branch_labels = None
depends_on = None

STUDY_CHECKS = (
    (
        "ck_studies_day_start_minutes",
        "studies",
        "day_start_minutes >= 0 AND day_start_minutes <= 1439",
    ),
    (
        "ck_studies_time_grid",
        "studies",
        "time_step_minutes IN (5, 10, 15, 20, 30, 60) "
        "AND min_duration_minutes >= time_step_minutes "
        "AND min_duration_minutes <= 1440 "
        "AND min_duration_minutes % time_step_minutes = 0",
    ),
    (
        "ck_study_participant_skip_reason",
        "study_participants",
        "skip_reason_code IS NULL OR skipped_at IS NOT NULL",
    ),
)

UX_EVENT_INDEX = "ix_ux_events_received_at"


def upgrade() -> None:
    for name, table, condition in STUDY_CHECKS:
        op.create_check_constraint(name, table, condition)
    op.create_index(UX_EVENT_INDEX, "ux_events", ["received_at"])


def downgrade() -> None:
    op.drop_index(UX_EVENT_INDEX, table_name="ux_events")
    for name, table, _condition in reversed(STUDY_CHECKS):
        op.drop_constraint(name, table, type_="check")
