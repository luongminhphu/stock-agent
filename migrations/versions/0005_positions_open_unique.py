"""Một vị thế mở cho mỗi (user, ticker) — partial unique index (D-01).

Revision ID: 0005_positions_open_unique
Revises: 0004_job_runs
Create Date: 2026-11-16

Additive: one index. On PostgreSQL it is built CONCURRENTLY (no write lock on
`positions`), so it runs outside the migration transaction. If duplicate open positions
already exist the upgrade stops with the offending (user_id, ticker) pairs listed —
merge or close them by hand first; nothing is changed automatically.
Downgrade drops the index.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0005_positions_open_unique"
down_revision: str | None = "0004_job_runs"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None

INDEX = "uq_positions_open_user_ticker"


def upgrade() -> None:
    bind = op.get_bind()
    dupes = bind.execute(
        sa.text(
            "SELECT user_id, ticker, COUNT(*) FROM positions WHERE closed_at IS NULL "
            "GROUP BY user_id, ticker HAVING COUNT(*) > 1"
        )
    ).all()
    if dupes:
        pairs = ", ".join(f"{u}/{t} ×{n}" for u, t, n in dupes)
        raise RuntimeError(
            f"{INDEX}: có vị thế mở trùng ({pairs}). Gộp hoặc đóng chúng trước khi nâng cấp."
        )
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.create_index(
                INDEX,
                "positions",
                ["user_id", "ticker"],
                unique=True,
                postgresql_where=sa.text("closed_at IS NULL"),
                postgresql_concurrently=True,
                if_not_exists=True,
            )
    else:
        op.create_index(
            INDEX,
            "positions",
            ["user_id", "ticker"],
            unique=True,
            sqlite_where=sa.text("closed_at IS NULL"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.drop_index(
                INDEX, table_name="positions", postgresql_concurrently=True, if_exists=True
            )
    else:
        op.drop_index(INDEX, table_name="positions")
