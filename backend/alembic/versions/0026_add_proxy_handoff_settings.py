"""add the proxy between-children page text and the copy toggle

Revision ID: 0026_add_proxy_handoff_settings
Revises: 0025_add_proxy_studies
Create Date: 2026-11-29 00:00:00.000000

A proxy parent moves from one child's questionnaire to the next. The client
shows a full page between them; two study settings shape it:

* ``studies.allow_template_copy`` -- offer the previous child's entries as a
  starting point. Default true. The page itself is always shown, so a study that
  turns copying off still gets the transition and the explanation.
* ``studies.study_text_proxy_handoff`` -- the localized page text, with
  ``{previous_child}`` and ``{next_child}`` placeholders. NULL keeps the
  frontend's localized default.

Both are additive and every existing study keeps behaving as before: copying
was already available to proxy studies, and the frontend default text is used
until a study overrides it.
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "0026_add_proxy_handoff_settings"
down_revision = "0025_add_proxy_studies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "studies",
        sa.Column(
            "allow_template_copy",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    op.add_column(
        "studies",
        sa.Column("study_text_proxy_handoff", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("studies", "study_text_proxy_handoff")
    op.drop_column("studies", "allow_template_copy")
