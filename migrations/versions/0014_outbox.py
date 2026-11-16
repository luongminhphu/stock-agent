"""Bảng outbox cho side effect ra ngoài (Discord, AI) — giao ít nhất một lần từ process bot.

Revision ID: 0014_outbox
Revises: 0013_fk_indexes_alert_dedup
Create Date: 2026-11-16

Additive only: one new table plus its unique constraint and one index, created empty, so
no lock is taken on existing tables. Downgrade drops the table; pending rows (side
effects not yet delivered) are lost, which is acceptable operational data.

Numbered 0010 to leave room for 0008–0009 that may land on other branches; when rebasing,
re-point ``down_revision`` at the head of the target branch.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0014_outbox"
down_revision: str | None = "0013_fk_indexes_alert_dedup"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "outbox",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("kind", sa.String(length=64), nullable=False),
        sa.Column("dedup_key", sa.String(length=200), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("kind", "dedup_key", name="uq_outbox_kind_dedup_key"),
    )
    op.create_index("ix_outbox_due", "outbox", ["sent_at", "available_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_outbox_due", table_name="outbox")
    op.drop_table("outbox")
