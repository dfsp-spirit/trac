"""add the parsed device summary to participant feedback

Revision ID: 0037_add_feedback_device
Revises: 0036_add_study_feedback
Create Date: 2026-12-10 00:00:00.000000

Additive only.

A technical report is only actionable if the browser is known, so when a study
also enables ``save_browser_identification`` the feedback endpoint summarises the
stored snapshot onto the row: browser family and major version, OS family and the
coarse device class. Never the raw user agent, and still no participant id.

All four columns are nullable, so a deployment that already ran 0036 upgrades
without touching a row; studies that do not collect browser data keep them
empty.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0037_add_feedback_device"
down_revision = "0036_add_study_feedback"
branch_labels = None
depends_on = None

TABLE = "study_feedback"
COLUMNS = (
    ("client_browser", 32),
    ("client_browser_version", 16),
    ("client_os", 32),
    ("client_device", 16),
)


def upgrade() -> None:
    for name, length in COLUMNS:
        op.add_column(
            TABLE,
            sa.Column(name, sa.String(length=length), nullable=True),
        )


def downgrade() -> None:
    for name, _ in COLUMNS:
        op.drop_column(TABLE, name)
