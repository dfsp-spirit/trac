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


def _drop_mssql_default_constraint() -> None:
    """Drop SQL Server's auto-named default before dropping its column.

    ``0002`` created ``inactivity_timeout_stress_time_left`` with
    ``server_default=5``; SQL Server turns that into a ``DF__...`` constraint,
    and refuses ``ALTER TABLE ... DROP COLUMN`` while the constraint depends on
    the column. The name is generated per database, so it has to be looked up.
    """
    if op.get_bind().dialect.name != "mssql":
        return
    op.execute(
        """
        DECLARE @constraint sysname;
        DECLARE @statement nvarchar(max);
        SELECT @constraint = dc.name
        FROM sys.default_constraints AS dc
        JOIN sys.columns AS c
          ON c.object_id = dc.parent_object_id
         AND c.column_id = dc.parent_column_id
        WHERE dc.parent_object_id = OBJECT_ID(N'studies')
          AND c.name = N'inactivity_timeout_stress_time_left';
        IF @constraint IS NOT NULL
        BEGIN
            SET @statement =
                N'ALTER TABLE studies DROP CONSTRAINT ' + QUOTENAME(@constraint);
            EXEC sp_executesql @statement;
        END
        """
    )


def upgrade() -> None:
    _drop_mssql_default_constraint()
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
