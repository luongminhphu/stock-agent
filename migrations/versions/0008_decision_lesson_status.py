"""Trạng thái bài học AI cho decision_logs (S-13, segment thesis).

Revision ID: 0008_decision_lesson_status
Revises: 0007_behavior_log_index
Create Date: 2026-11-16

Adds lesson_status / lesson_attempts / lesson_claimed_at so the replay job can claim
work idempotently and retry a failed AI lesson instead of losing it.

Backfill:
  * rows that already carry a lesson or pattern -> 'done'
  * rows whose outcome was evaluated before this revision but have no lesson ->
    'skipped' (legacy; avoids a one-off AI cost spike over the whole history).
    Set them back to 'pending' by hand to replay them.
  * everything else stays 'pending' (server default).

Additive with constant server defaults (no table rewrite on PostgreSQL 11+).
Downgrade drops the three columns.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0008_decision_lesson_status"
down_revision: str | None = "0007_behavior_log_index"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None

TABLE = "decision_logs"


def upgrade() -> None:
    with op.batch_alter_table(TABLE) as batch:
        batch.add_column(
            sa.Column("lesson_status", sa.String(16), nullable=False, server_default="pending")
        )
        batch.add_column(
            sa.Column("lesson_attempts", sa.Integer(), nullable=False, server_default="0")
        )
        batch.add_column(sa.Column("lesson_claimed_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(
        sa.text(
            f"UPDATE {TABLE} SET lesson_status = 'done' "
            "WHERE key_lesson IS NOT NULL OR pattern_detected IS NOT NULL"
        )
    )
    op.execute(
        sa.text(
            f"UPDATE {TABLE} SET lesson_status = 'skipped' "
            "WHERE lesson_status = 'pending' AND outcome_evaluated_at IS NOT NULL"
        )
    )


def downgrade() -> None:
    with op.batch_alter_table(TABLE) as batch:
        batch.drop_column("lesson_claimed_at")
        batch.drop_column("lesson_attempts")
        batch.drop_column("lesson_status")
