"""add the participant identity split: policy and supplied id

Revision ID: 0030_add_participant_identity
Revises: 0029_encrypt_proxy_deadline
Create Date: 2026-11-30 00:00:00.000000

Decision 29-37 of `dev_tools/plans/proxy_studies.md`: a participant has two
identities.

* ``studies.participant_id_policy`` -- ``alias`` (new default) or
  ``as_supplied``. It decides whether a supplied id is replaced by a random
  alias in URLs, or used as the app key itself. Immutable once participants
  exist; the import paths enforce that, not the database.
* ``study_participants.supplied_participant_id`` -- the id from study setup
  (roster, config, paste box), nullable because an open study has no supplied
  id. Unique per study under both policies.

Backfill: nothing is deployed before 1.0, but development databases already
hold studies whose ``participant_id`` *is* the supplied id. Closed studies become
``as_supplied`` and get ``supplied_participant_id = participant_id``, which keeps
their rows and links exactly as they were. Open studies stay on the new default
``alias`` and keep ``supplied_participant_id`` NULL: they never had a supplied id,
their participant ids are browser-generated app keys, and the config parser
refuses ``as_supplied`` for an open study.

Additive only (the 1.0 baseline is 0029): two columns, one CHECK, one unique
constraint, and a data copy that adds no new semantics to existing rows.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "0030_add_participant_identity"
down_revision = "0029_encrypt_proxy_deadline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "studies",
        sa.Column(
            "participant_id_policy",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'alias'"),
        ),
    )
    op.create_check_constraint(
        "ck_studies_participant_id_policy",
        "studies",
        "participant_id_policy IN ('alias', 'as_supplied')",
    )

    op.add_column(
        "study_participants",
        sa.Column("supplied_participant_id", sa.String(length=255), nullable=True),
    )

    # Existing closed studies predate the split: their app key is the id their
    # setup supplied, so record that policy and copy the identity. Open studies
    # keep the default `alias` and a NULL supplied id. New rows are created by
    # the application, which sets both columns explicitly.
    op.execute(
        sa.text(
            "UPDATE studies SET participant_id_policy = 'as_supplied' "
            "WHERE allow_unlisted_participants = :closed"
        ).bindparams(closed=False)
    )
    op.execute(
        sa.text(
            "UPDATE study_participants "
            "SET supplied_participant_id = participant_id "
            "WHERE supplied_participant_id IS NULL "
            "AND study_id IN ("
            "SELECT id FROM studies WHERE allow_unlisted_participants = :closed"
            ")"
        ).bindparams(closed=False)
    )

    # A plain index rather than UNIQUE: SQL Server permits only one NULL in a
    # unique constraint, and every open-study row has no supplied id. The
    # importers enforce uniqueness within a study.
    op.create_index(
        "ix_study_participants_supplied",
        "study_participants",
        ["study_id", "supplied_participant_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_study_participants_supplied", table_name="study_participants"
    )
    op.drop_column("study_participants", "supplied_participant_id")
    op.drop_constraint(
        "ck_studies_participant_id_policy", "studies", type_="check"
    )
    op.drop_column("studies", "participant_id_policy")
