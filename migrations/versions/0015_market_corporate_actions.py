"""Bảng sự kiện doanh nghiệp (ngày GDKHQ) để điều chỉnh và kiểm chéo giá cho src/stats.

Revision ID: 0015_market_corporate_actions
Revises: 0014_outbox
Create Date: 2026-11-18

Additive only: one new empty table with its unique and check constraints, so no lock is taken
on existing tables and no data is touched. Downgrade drops the table (corporate actions can be
re-entered or re-synced from the source).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0015_market_corporate_actions"
down_revision: str | None = "0014_outbox"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None

# Frozen copy of src.stats.adjust.CorporateActionKind at the time of this migration.
_KINDS = ("cash_dividend", "stock_dividend", "bonus_shares", "split", "rights_issue")


def upgrade() -> None:
    op.create_table(
        "market_corporate_actions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("ticker", sa.String(length=20), nullable=False),
        sa.Column("ex_date", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("ratio", sa.Float(), nullable=True),
        sa.Column("cash_per_share", sa.Float(), nullable=True),
        sa.Column("subscription_price", sa.Float(), nullable=True),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticker", "ex_date", "kind", name="uq_market_corporate_actions_key"),
        sa.CheckConstraint(
            "kind IN ({})".format(", ".join(f"'{k}'" for k in _KINDS)),
            name="ck_market_corporate_actions_kind",
        ),
    )


def downgrade() -> None:
    op.drop_table("market_corporate_actions")
