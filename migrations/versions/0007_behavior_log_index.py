"""Index ghép user_behavior_logs(user_id, created_at) (D-26, segment ai).

Revision ID: 0007_behavior_log_index
Revises: 0006_composite_indexes
Create Date: 2026-11-16

Additive only; PostgreSQL builds it CONCURRENTLY (no write lock). Downgrade drops it.
"""

from __future__ import annotations

from alembic import op

revision: str = "0007_behavior_log_index"
down_revision: str | None = "0006_composite_indexes"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None

NAME, TABLE, COLS = (
    "ix_user_behavior_logs_user_created",
    "user_behavior_logs",
    ["user_id", "created_at"],
)


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.create_index(NAME, TABLE, COLS, postgresql_concurrently=True, if_not_exists=True)
    else:
        op.create_index(NAME, TABLE, COLS)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.drop_index(NAME, table_name=TABLE, postgresql_concurrently=True, if_exists=True)
    else:
        op.drop_index(NAME, table_name=TABLE)
