"""Xoá thesis giữ lại nhật ký quyết định: FK decision_logs.thesis_id ON DELETE SET NULL (D-07).

Revision ID: 0011_decision_thesis_set_null
Revises: 0010_thesis_snapshot_date
Create Date: 2026-11-16

OWNER APPROVED (behaviour change): deleting a thesis used to cascade-delete its
decision_logs, losing the journal that accuracy/lesson analytics read. The FK now sets
thesis_id to NULL instead (the column is already nullable).

PostgreSQL: drop the old FK and add the new one NOT VALID (no full-table scan under
ACCESS EXCLUSIVE), then VALIDATE it (SHARE UPDATE EXCLUSIVE, writes keep flowing).
Existing rows already satisfy it. SQLite: batch table rebuild.
Downgrade restores ON DELETE CASCADE.
"""

from __future__ import annotations

from alembic import op

revision: str = "0011_decision_thesis_set_null"
down_revision: str | None = "0010_thesis_snapshot_date"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None

TABLE = "decision_logs"
FK = "decision_logs_thesis_id_fkey"  # PostgreSQL default name (baseline)
SQLITE_NAMING = {"fk": "%(table_name)s_%(column_0_name)s_fkey"}


def _swap(ondelete: str) -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.drop_constraint(FK, TABLE, type_="foreignkey")
        op.create_foreign_key(
            FK, TABLE, "theses", ["thesis_id"], ["id"], ondelete=ondelete, postgresql_not_valid=True
        )
        op.execute(f"ALTER TABLE {TABLE} VALIDATE CONSTRAINT {FK}")
    else:
        with op.batch_alter_table(
            TABLE, recreate="always", naming_convention=SQLITE_NAMING
        ) as batch:
            batch.drop_constraint(FK, type_="foreignkey")
            batch.create_foreign_key(FK, "theses", ["thesis_id"], ["id"], ondelete=ondelete)


def upgrade() -> None:
    _swap("SET NULL")


def downgrade() -> None:
    _swap("CASCADE")
