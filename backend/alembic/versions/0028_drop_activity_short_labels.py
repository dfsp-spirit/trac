"""drop the never-rendered activity i18n labels

Revision ID: 0028_drop_activity_short_labels
Revises: 0027_add_integrity_constraints
Create Date: 2026-11-30 00:00:00.000000

Destructive, and deliberately so. `study_available_activity_i18n` carried
`label`, `short` and `vshort` because the activities file did; no client renders
any of them and no query ever read them back. They were written on import and
then only counted and deleted with the study, so this drops three write-only
columns rather than losing information.

The activity `label` that *was* read lived in `Study.activities_json_data` and is
now `search_terms` (activities schema version 3). That JSON is not touched here:
the documents are re-written by `tud studies import`, and the parser refuses a
file that still uses `label` instead of silently dropping it.

Nothing else in the database identifies an activity's display text: the `name`
column stays and remains the only one the clients read.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = "0028_drop_activity_short_labels"
down_revision = "0027_add_integrity_constraints"
branch_labels = None
depends_on = None

TABLE = "study_available_activity_i18n"
COLUMNS = ("label", "short", "vshort")


def upgrade() -> None:
    for column in COLUMNS:
        op.drop_column(TABLE, column)


def downgrade() -> None:
    # Restoring the columns restores the shape, not the values: they were never
    # read, so no export or backup depends on them. Anything that reads them
    # again must repopulate them by re-importing the activities files.
    for column in COLUMNS:
        op.add_column(TABLE, sa.Column(column, sa.String(255), nullable=True))
