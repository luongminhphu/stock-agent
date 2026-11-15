"""Sổ ghi lần chạy job theo ngày (job_runs) — idempotent scheduler, chạy bù khi restart.

Revision ID: 0004_job_runs
Revises: 0003_deriv_sim
Create Date: 2026-11-15

Additive only: new table, no locks on existing tables. Downgrade drops it
(ledger history is operational data, safe to lose).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0004_job_runs"
down_revision: str | None = "0003_deriv_sim"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "job_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("job", sa.String(length=64), nullable=False),
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("run_id", sa.String(length=16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job", "run_date", name="uq_job_runs_job_date"),
    )


def downgrade() -> None:
    op.drop_table("job_runs")
