"""investor_profiles.snapshot_date: DateTime(timezone) → Date theo ngày ICT (D-09).

Revision ID: 0012_profile_snapshot_date
Revises: 0011_decision_thesis_set_null
Create Date: 2026-11-16

OWNER APPROVED: the ORM declared ``Mapped[date]`` on a ``DateTime(timezone=True)``
column and wrote a UTC timestamp, so a snapshot built shortly after midnight ICT
was dated the previous day. The column becomes a plain ``Date`` holding the ICT
calendar day:

    USING (snapshot_date AT TIME ZONE 'Asia/Ho_Chi_Minh')::date

so an existing value can move one day forward (UTC 17:00–23:59 = next ICT day).
The table is tiny (one row per morning), the rewrite is brief.

SQLite (dev files): the batch rebuild CASTs to the new type (NUMERIC affinity would
turn '2026-11-16' into 2026), so the ICT dates are stashed in a temp table and written
back after the rebuild.
Downgrade: back to timestamptz at ICT midnight of that day (the original time of day
is not recoverable).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0012_profile_snapshot_date"
down_revision: str | None = "0011_decision_thesis_set_null"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None

TABLE, COL = "investor_profiles", "snapshot_date"


def _sqlite_retype(new_type: sa.types.TypeEngine, old_type: sa.types.TypeEngine, expr: str) -> None:
    op.execute(sa.text("DROP TABLE IF EXISTS _ip_dates"))
    op.execute(sa.text(f"CREATE TEMP TABLE _ip_dates AS SELECT id, {expr} AS v FROM {TABLE}"))
    with op.batch_alter_table(TABLE) as batch:
        batch.alter_column(COL, type_=new_type, existing_type=old_type, existing_nullable=False)
    op.execute(
        sa.text(
            f"UPDATE {TABLE} SET {COL} = (SELECT v FROM _ip_dates WHERE _ip_dates.id = {TABLE}.id)"
        )
    )
    op.execute(sa.text("DROP TABLE _ip_dates"))


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        _sqlite_retype(sa.Date(), sa.DateTime(timezone=True), f"date({COL}, '+7 hours')")
        return
    op.alter_column(
        TABLE,
        COL,
        type_=sa.Date(),
        existing_type=sa.DateTime(timezone=True),
        existing_nullable=False,
        postgresql_using=f"({COL} AT TIME ZONE 'Asia/Ho_Chi_Minh')::date",
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        _sqlite_retype(sa.DateTime(timezone=True), sa.Date(), f"datetime({COL}, '-7 hours')")
        return
    op.alter_column(
        TABLE,
        COL,
        type_=sa.DateTime(timezone=True),
        existing_type=sa.Date(),
        existing_nullable=False,
        postgresql_using=f"({COL}::timestamp AT TIME ZONE 'Asia/Ho_Chi_Minh')",
    )
