"""add studies.show_skip_option_in_review_screen

Revision ID: 0042_add_skip_review_setting
Revises: 0041_add_inline_tasks
Create Date: 2026-12-21 00:00:00.000000

Additive only.

* ``studies.show_skip_option_in_review_screen`` -- UI-only companion to
  ``allow_skip_timeuse`` that decides whether the review screen's
  incomplete-submit notice offers the skip route. Defaults to true, so existing
  studies that allow skipping get the new route unless they opt out.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0042_add_skip_review_setting"
down_revision = "0041_add_inline_tasks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "studies",
        sa.Column(
            "show_skip_option_in_review_screen",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column("studies", "show_skip_option_in_review_screen")
