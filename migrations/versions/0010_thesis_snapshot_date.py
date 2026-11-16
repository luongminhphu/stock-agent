"""Một snapshot giá mỗi thesis mỗi ngày ICT — snapshot_date + unique (S-14).

Revision ID: 0010_thesis_snapshot_date
Revises: 0009_decision_source_ref
Create Date: 2026-11-16

OWNER APPROVED (behaviour change): the daily thesis snapshot ran on weekends/holidays
and `/run_snapshot` inserted a second row each time, so backtesting averages and counts
were computed over duplicates.

1. Add thesis_snapshots.snapshot_date (Date, NULL).
2. Backfill it for daily *price* snapshots only (price_at_snapshot IS NOT NULL AND
   verdict IS NULL) with the ICT calendar day of snapshotted_at. Review snapshots
   (score/verdict, written by review_service) keep NULL and are untouched.
3. Delete duplicate price snapshots, keeping the EARLIEST row per (thesis_id,
   snapshot_date) (ties broken by lowest id). The number of deleted rows is logged.
4. Unique index (thesis_id, snapshot_date), CONCURRENTLY on PostgreSQL.

Downgrade drops the index and the column. Rows deleted in step 3 are NOT restored
(take a backup of thesis_snapshots first if they matter).
"""

from __future__ import annotations

import logging

import sqlalchemy as sa
from alembic import op

revision: str = "0010_thesis_snapshot_date"
down_revision: str | None = "0009_decision_source_ref"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None

TABLE = "thesis_snapshots"
INDEX = "uq_thesis_snapshots_thesis_date"
COLS = ["thesis_id", "snapshot_date"]
log = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    with op.batch_alter_table(TABLE) as batch:
        batch.add_column(sa.Column("snapshot_date", sa.Date(), nullable=True))

    ict_day = (
        "(snapshotted_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date"
        if is_pg
        else "date(snapshotted_at, '+7 hours')"
    )
    bind.execute(
        sa.text(
            f"UPDATE {TABLE} SET snapshot_date = {ict_day} "
            "WHERE price_at_snapshot IS NOT NULL AND verdict IS NULL "
            "AND snapshotted_at IS NOT NULL"
        )
    )
    deleted = bind.execute(
        sa.text(
            f"DELETE FROM {TABLE} WHERE id IN ("
            "  SELECT id FROM ("
            "    SELECT id, ROW_NUMBER() OVER ("
            "      PARTITION BY thesis_id, snapshot_date ORDER BY snapshotted_at, id"
            f"    ) AS rn FROM {TABLE} WHERE snapshot_date IS NOT NULL"
            "  ) ranked WHERE rn > 1"
            ")"
        )
    ).rowcount
    log.info("%s: deleted %s duplicate daily price snapshot(s)", revision, deleted)

    if is_pg:
        with op.get_context().autocommit_block():
            op.create_index(
                INDEX, TABLE, COLS, unique=True, postgresql_concurrently=True, if_not_exists=True
            )
    else:
        op.create_index(INDEX, TABLE, COLS, unique=True)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.drop_index(INDEX, table_name=TABLE, postgresql_concurrently=True, if_exists=True)
    else:
        op.drop_index(INDEX, table_name=TABLE)
    with op.batch_alter_table(TABLE) as batch:
        batch.drop_column("snapshot_date")
