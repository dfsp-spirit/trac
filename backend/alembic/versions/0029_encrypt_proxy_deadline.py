"""seal the proxy family deadline at rest

Revision ID: 0029_encrypt_proxy_deadline
Revises: 0028_drop_activity_short_labels
Create Date: 2026-11-30 00:00:00.000000

Decision 27 of `dev_tools/plans/proxy_studies.md`: the family deadline is
derived from a child's birth date, so it identifies a child as surely as the
name does, and it must not be readable in a database dump. It moves from a plain
``proxy_deadline_at`` timestamp to ``proxy_deadline_at_encrypted``, sealed by
`encrypted_fields.py` with the parent row's participant id as associated data.

Destructive: the plaintext column is dropped. Its values cannot be converted
here, because the migration has no access to the encryption key (the key is
deliberately outside the database and outside every backup). Existing families
therefore lose their deadline until the roster is re-uploaded, which is the
documented repair path and is why the roster import is idempotent. Nothing is
deployed before 1.0, so in practice there are only development databases.

The 1.0 baseline moves to this revision (see tests/unit/test_migration_policy.py):
after the release, dropping a column in an upgrade is forbidden.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = "0029_encrypt_proxy_deadline"
down_revision = "0028_drop_activity_short_labels"
branch_labels = None
depends_on = None

TABLE = "study_participants"


def upgrade() -> None:
    op.add_column(
        TABLE, sa.Column("proxy_deadline_at_encrypted", sa.String(255), nullable=True)
    )
    op.drop_column(TABLE, "proxy_deadline_at")


def downgrade() -> None:
    # Restores the shape, not the values: the tokens are gone with the dropped
    # rows and only a roster re-upload can rebuild them.
    op.add_column(
        TABLE,
        sa.Column("proxy_deadline_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.drop_column(TABLE, "proxy_deadline_at_encrypted")
