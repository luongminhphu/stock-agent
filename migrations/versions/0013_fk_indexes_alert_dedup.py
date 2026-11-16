"""Index FK position_edits/reminders + unique alert dedup mở (D-06, D-33).

Revision ID: 0013_fk_indexes_alert_dedup
Revises: 0012_profile_snapshot_date
Create Date: 2026-11-16

* ix_position_edits_position_id — plain index on an unindexed FK (portfolio).
* ix_reminders_watchlist_item_id — UNIQUE: the ORM maps Reminder 1:1 to its
  watchlist item (watchlist).
* uq_alerts_user_dedup_key_open — partial UNIQUE (user_id, dedup_key) WHERE status
  IN ('active', 'triggered'): closes the check-then-insert race (watchlist).

Nothing is deleted. Before each UNIQUE index the upgrade checks for duplicates and,
if any exist, STOPS with the offending rows listed — resolve them by hand (merge the
reminders / dismiss the extra alerts), then re-run. Indexes are built CONCURRENTLY on
PostgreSQL (no write lock), outside the migration transaction. Downgrade drops them.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0013_fk_indexes_alert_dedup"
down_revision: str | None = "0012_profile_snapshot_date"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None

OPEN = "status IN ('active', 'triggered')"

# (name, table, columns, unique, where, duplicate-check SQL)
INDEXES: list[tuple[str, str, list[str], bool, str | None, str | None]] = [
    ("ix_position_edits_position_id", "position_edits", ["position_id"], False, None, None),
    (
        "ix_reminders_watchlist_item_id",
        "reminders",
        ["watchlist_item_id"],
        True,
        None,
        "SELECT watchlist_item_id, COUNT(*), MIN(id), MAX(id) FROM reminders "
        "GROUP BY watchlist_item_id HAVING COUNT(*) > 1 ORDER BY watchlist_item_id",
    ),
    (
        "uq_alerts_user_dedup_key_open",
        "alerts",
        ["user_id", "dedup_key"],
        True,
        OPEN,
        "SELECT user_id, dedup_key, COUNT(*), MIN(id), MAX(id) FROM alerts "
        f"WHERE dedup_key IS NOT NULL AND {OPEN} "
        "GROUP BY user_id, dedup_key HAVING COUNT(*) > 1 ORDER BY user_id, dedup_key",
    ),
]


def _check_duplicates(bind: sa.engine.Connection) -> None:
    problems: list[str] = []
    for name, _table, _cols, _unique, _where, check in INDEXES:
        if check is None:
            continue
        rows = bind.execute(sa.text(check)).all()
        if rows:
            listed = "; ".join(" / ".join(str(v) for v in r) for r in rows[:50])
            more = f" (+{len(rows) - 50} more)" if len(rows) > 50 else ""
            problems.append(
                f"{name}: {len(rows)} duplicate group(s) [key / count / min id / max id]: {listed}{more}"
            )
    if problems:
        raise RuntimeError(
            "0013: dữ liệu trùng, chưa tạo được unique index. Xử lý tay rồi chạy lại:\n  "
            + "\n  ".join(problems)
        )


def upgrade() -> None:
    bind = op.get_bind()
    _check_duplicates(bind)  # before any DDL: stop with nothing changed
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            for name, table, cols, unique, where, _ in INDEXES:
                op.create_index(
                    name,
                    table,
                    cols,
                    unique=unique,
                    postgresql_where=sa.text(where) if where else None,
                    postgresql_concurrently=True,
                    if_not_exists=True,
                )
    else:
        for name, table, cols, unique, where, _ in INDEXES:
            op.create_index(
                name, table, cols, unique=unique, sqlite_where=sa.text(where) if where else None
            )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            for name, table, *_ in reversed(INDEXES):
                op.drop_index(name, table_name=table, postgresql_concurrently=True, if_exists=True)
    else:
        for name, table, *_ in reversed(INDEXES):
            op.drop_index(name, table_name=table)
