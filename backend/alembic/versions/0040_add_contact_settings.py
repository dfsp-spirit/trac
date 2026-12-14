"""add participant-facing contact settings

Revision ID: 0040_add_contact_settings
Revises: 0039_add_task_confirm_source
Create Date: 2026-12-14 00:00:00.000000

Additive only.

* ``studies.study_contact_email`` / ``studies.study_contact_note`` -- the
  study team's contact for the in-app contact page (issue #193).
* ``server_settings.support_contact`` -- the deployment-wide technical support
  contact, editable by a super admin without a restart.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0040_add_contact_settings"
down_revision = "0039_add_task_confirm_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "studies",
        sa.Column("study_contact_email", sa.String(length=320), nullable=True),
    )
    op.add_column(
        "studies",
        sa.Column("study_contact_note", sa.JSON(), nullable=True),
    )
    op.add_column(
        "server_settings",
        sa.Column("support_contact", sa.String(length=2048), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("server_settings", "support_contact")
    op.drop_column("studies", "study_contact_note")
    op.drop_column("studies", "study_contact_email")
