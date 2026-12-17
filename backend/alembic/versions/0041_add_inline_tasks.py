"""add inline questionnaire tasks

Revision ID: 0041_add_inline_tasks
Revises: 0040_add_contact_settings
Create Date: 2026-12-16 00:00:00.000000

Additive only.

* ``study_external_tasks.task_type`` -- ``external_link`` (the existing kind) or
  ``inline_questionnaire``. Existing rows default to ``external_link``.
* ``study_inline_task_responses`` -- one submitted answer set per inline-task
  assignment, with the question definition snapshot used at submission time.
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision = "0041_add_inline_tasks"
down_revision = "0040_add_contact_settings"
branch_labels = None
depends_on = None

TASK_TABLE = "study_external_tasks"
RESPONSE_TABLE = "study_inline_task_responses"


def upgrade() -> None:
    op.add_column(
        TASK_TABLE,
        sa.Column(
            "task_type",
            sa.String(length=32),
            nullable=False,
            server_default="external_link",
        ),
    )
    op.create_table(
        RESPONSE_TABLE,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("study_id", sa.Integer(), nullable=False),
        sa.Column("assignment_id", sa.Integer(), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("schema_revision", sa.String(length=64), nullable=False),
        sa.Column("questionnaire_snapshot", sa.JSON(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["study_id"], ["studies.id"]),
        sa.ForeignKeyConstraint(
            ["assignment_id"], ["study_external_task_assignments.id"]
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "assignment_id", name="uq_inline_task_response_assignment"
        ),
    )
    op.create_index(
        "ix_inline_task_responses_study",
        RESPONSE_TABLE,
        ["study_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_inline_task_responses_study", table_name=RESPONSE_TABLE)
    op.drop_table(RESPONSE_TABLE)
    op.drop_column(TASK_TABLE, "task_type")
