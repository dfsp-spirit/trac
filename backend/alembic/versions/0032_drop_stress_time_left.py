"""drop the write-only inactivity stress column before 1.0

Revision ID: 0032_drop_stress_time_left
Revises: 0031_add_consent_text_revision
Create Date: 2026-12-01 00:00:00.000000

``studies.inactivity_timeout_stress_time_left`` belonged to the old client's
two-phase countdown. It has not been read, written or exported for a long time;
it survived only because the additive contract after the previous baseline
forbids ``drop_column``.

Nothing is deployed with production data yet, so this is the last window in
which the column can simply go. The 1.0 baseline moves to this revision and the
additive rule starts here. No other value changes.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "0032_drop_stress_time_left"
down_revision = "0031_add_consent_text_revision"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("studies", "inactivity_timeout_stress_time_left")


def downgrade() -> None:
    op.add_column(
        "studies",
        sa.Column(
            "inactivity_timeout_stress_time_left",
            sa.Integer(),
            nullable=False,
            server_default="5",
        ),
    )
