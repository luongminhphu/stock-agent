"""Bảng glossary_suggestions (đề xuất thuật ngữ của AI chờ duyệt) và user_settings (cấp độ giải thích).

Revision ID: 0017_glossary
Revises: 0016_thesis_invalidation_rules
Create Date: 2026-11-18

Additive only: two new, empty tables with CHECK constraints and two indexes, so no lock is
taken on existing tables. Downgrade drops both tables, which discards pending/reviewed AI
suggestions and the stored explain level (the default ``co_ban`` applies again).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0017_glossary"
down_revision: str | None = "0016_thesis_invalidation_rules"
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "glossary_suggestions",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("term", sa.String(length=80), nullable=False),
        sa.Column("definition", sa.Text(), nullable=False),
        sa.Column("example", sa.Text(), nullable=False),
        sa.Column("why", sa.Text(), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')", name="ck_glossary_suggestions_status"
        ),
        sa.CheckConstraint(
            "level IN ('co_ban', 'chuyen_sau')", name="ck_glossary_suggestions_level"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_glossary_suggestions_status", "glossary_suggestions", ["status", "created_at"]
    )
    op.create_index("ix_glossary_suggestions_key", "glossary_suggestions", ["key"])
    op.create_table(
        "user_settings",
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("explain_level", sa.String(length=16), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "explain_level IN ('co_ban', 'chuyen_sau')", name="ck_user_settings_explain_level"
        ),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("user_settings")
    op.drop_index("ix_glossary_suggestions_key", table_name="glossary_suggestions")
    op.drop_index("ix_glossary_suggestions_status", table_name="glossary_suggestions")
    op.drop_table("glossary_suggestions")
