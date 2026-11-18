"""Cột theses.invalidation_rules: điều kiện "khi nào tôi sai?" định lượng do người dùng đặt.

Revision ID: 0016_thesis_invalidation_rules
Revises: 0015_market_corporate_actions
Create Date: 2026-11-18

Additive only: one nullable JSON column, no default, so PostgreSQL adds it as a metadata-only
change (no table rewrite, brief ACCESS EXCLUSIVE lock) and existing rows read NULL (= no rule,
the belief templates are used as before). The value is a list of
``stats.invalidation.InvalidationRule`` JSON dumps, validated by the thesis service on write.
Downgrade drops the column, which discards the stored rules (they can be entered again).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0016_thesis_invalidation_rules"
down_revision: str | None = "0015_market_corporate_actions"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("theses", sa.Column("invalidation_rules", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("theses") as batch:
        batch.drop_column("invalidation_rules")
