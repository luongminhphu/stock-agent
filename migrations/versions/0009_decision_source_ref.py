"""source_ref + unique (user_id, source_ref, decision_type) trên decision_logs (A-23).

Revision ID: 0009_decision_source_ref
Revises: 0008_decision_lesson_status
Create Date: 2026-11-16

Makes reaction-based execution signals idempotent: removing and re-adding a ✅/🔴
reaction on the same Discord message no longer appends another DecisionLog.

Additive: a nullable column (every existing row is NULL, and NULLs never conflict in a
unique index, so no dedupe is needed) and one unique index, built CONCURRENTLY on
PostgreSQL. Downgrade drops both.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0009_decision_source_ref"
down_revision: str | None = "0008_decision_lesson_status"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None

TABLE = "decision_logs"
INDEX = "uq_decision_logs_user_source_ref_type"
COLS = ["user_id", "source_ref", "decision_type"]


def upgrade() -> None:
    with op.batch_alter_table(TABLE) as batch:
        batch.add_column(sa.Column("source_ref", sa.String(64), nullable=True))
    if op.get_bind().dialect.name == "postgresql":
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
        batch.drop_column("source_ref")
