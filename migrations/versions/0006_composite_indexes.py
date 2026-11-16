"""Index ghép cho các truy vấn lọc + sắp xếp thật (D-26) — thesis và portfolio.

Revision ID: 0006_composite_indexes
Revises: 0005_positions_open_unique
Create Date: 2026-11-16

Additive only. PostgreSQL: CREATE INDEX CONCURRENTLY in an autocommit block (no write lock
on the tables). The existing single-column indexes are kept for now (dropping them is a
separate, later step once the new ones are confirmed in use). Downgrade drops the five.
"""

from __future__ import annotations

from alembic import op

revision: str = "0006_composite_indexes"
down_revision: str | None = "0005_positions_open_unique"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None

INDEXES: list[tuple[str, str, list[str]]] = [
    ("ix_thesis_reviews_thesis_reviewed", "thesis_reviews", ["thesis_id", "reviewed_at"]),
    ("ix_thesis_snapshots_thesis_snapshotted", "thesis_snapshots", ["thesis_id", "snapshotted_at"]),
    ("ix_decision_logs_user_type_at", "decision_logs", ["user_id", "decision_type", "decision_at"]),
    ("ix_trades_user_traded", "trades", ["user_id", "traded_at"]),
    ("ix_deriv_sim_ticks_user_at", "deriv_sim_ticks", ["user_id", "at"]),
]


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            for name, table, cols in INDEXES:
                op.create_index(name, table, cols, postgresql_concurrently=True, if_not_exists=True)
    else:
        for name, table, cols in INDEXES:
            op.create_index(name, table, cols)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            for name, table, _ in reversed(INDEXES):
                op.drop_index(name, table_name=table, postgresql_concurrently=True, if_exists=True)
    else:
        for name, table, _ in reversed(INDEXES):
            op.drop_index(name, table_name=table)
