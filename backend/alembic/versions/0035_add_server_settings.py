"""add the single-row server_settings table

Revision ID: 0035_add_server_settings
Revises: 0034_add_external_task_launch
Create Date: 2026-12-09 00:00:00.000000

Additive only.

The imprint and data-protection links were environment variables, so changing
them required restarting every worker. They are deployment-wide values that a
super admin may edit at runtime, hence one fixed-id row here. No row is seeded:
until the first save the application keeps using ``TUD_IMPRINT_URL`` and
``TUD_PRIVACY_URL`` as defaults (see ``server_settings.py``).
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0035_add_server_settings"
down_revision = "0034_add_external_task_launch"
branch_labels = None
depends_on = None

TABLE = "server_settings"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("imprint_url", sa.String(length=2048), nullable=True),
        sa.Column("privacy_url", sa.String(length=2048), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(length=255), nullable=True),
    )


def downgrade() -> None:
    op.drop_table(TABLE)
