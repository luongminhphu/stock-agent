"""Glossary ORM models: AI term suggestions awaiting review, and the owner's explain level.

Owner: glossary segment. Tables created by migration ``0017_glossary``.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.platform.db import Base

TERM_MAX = 80
KEY_MAX = 80
TEXT_MAX = 600

SUGGESTION_STATUSES = ("pending", "approved", "rejected")
EXPLAIN_LEVELS = ("co_ban", "chuyen_sau")


class GlossarySuggestion(Base):
    """A term definition proposed by AI. Visible to users only after the owner approves it."""

    __tablename__ = "glossary_suggestions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')", name="ck_glossary_suggestions_status"
        ),
        CheckConstraint("level IN ('co_ban', 'chuyen_sau')", name="ck_glossary_suggestions_level"),
        Index("ix_glossary_suggestions_status", "status", "created_at"),
        Index("ix_glossary_suggestions_key", "key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(KEY_MAX), nullable=False)
    term: Mapped[str] = mapped_column(String(TERM_MAX), nullable=False)
    definition: Mapped[str] = mapped_column(Text, nullable=False)
    example: Mapped[str] = mapped_column(Text, nullable=False)
    why: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reviewed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class UserSetting(Base):
    """Per-user display preferences (single owner today)."""

    __tablename__ = "user_settings"
    __table_args__ = (
        CheckConstraint(
            "explain_level IN ('co_ban', 'chuyen_sau')", name="ck_user_settings_explain_level"
        ),
    )

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    explain_level: Mapped[str] = mapped_column(String(16), nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
