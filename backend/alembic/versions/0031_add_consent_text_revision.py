"""record which consent text a participant agreed to, and index submission polling

Revision ID: 0031_add_consent_text_revision
Revises: 0030_add_participant_identity
Create Date: 2026-12-01 00:00:00.000000

Additive only.

* ``study_participants.consent_text_revision`` -- a hash of the consent text
  (the whole ``{language: text}`` map) at the moment consent was given. Study
  texts may be corrected after collection; without this, a stored "consent
  given" cannot be tied to the wording it referred to. Nullable: studies
  without consent, and consent given before this column existed, have no
  revision.

* ``ix_study_participants_study_submitted`` -- the extraction API's
  ``submitted=true&submitted_after=...`` polling filters on the submission
  timestamp inside one study.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "0031_add_consent_text_revision"
down_revision = "0030_add_participant_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "study_participants",
        sa.Column("consent_text_revision", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "ix_study_participants_study_submitted",
        "study_participants",
        ["study_id", "study_submitted_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_study_participants_study_submitted", table_name="study_participants"
    )
    op.drop_column("study_participants", "consent_text_revision")
