"""Thesis read-side for the AI context (contract ``ai-no-domain``).

Owner: thesis segment.

The ``ai`` segment must not import thesis. Instead ``src/ai/context_ports.py`` declares a
``ThesisContextSource`` Protocol and ``platform.bootstrap`` injects this implementation.
This module does NOT import ``ai``: it satisfies the port structurally.

Everything returned is a plain value or a thesis-owned dataclass (``ThesisHealthSnapshot``,
``ActiveThesisBrief``, ``DecisionRecord``) — no ORM object crosses into ``ai``. Read-only:
nothing here writes, commits or publishes events. Errors propagate; the AI-side caller owns
the SAVEPOINT, logging and fallback behaviour.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from src.thesis import behavioral_dna_service, health_snapshot, lesson_service
from src.thesis import service as thesis_service
from src.thesis.health_snapshot import ThesisHealthSnapshot
from src.thesis.models import DecisionLog, OutcomeVerdict, Thesis, ThesisDirection, ThesisStatus


@dataclass(frozen=True)
class ActiveThesisBrief:
    """Minimal projection of an active thesis for the legacy flat prompt summary."""

    ticker: str
    direction: ThesisDirection | str | None
    summary: str | None


@dataclass(frozen=True)
class DecisionRecord:
    """One DecisionLog row, flattened for investor-profile aggregation."""

    key_lesson: str | None
    pattern_detected: str | None
    decision_at: datetime.datetime | None
    outcome_evaluated_at: datetime.datetime | None
    has_verdict: bool
    is_correct: bool


class ThesisAIContextSource:
    """Stateless provider; every method takes the caller's session (same transaction)."""

    async def health_snapshots(
        self,
        session: Any,
        user_id: str,
        *,
        ticker_context_service: Any | None,
        quote_service: Any | None,
    ) -> list[ThesisHealthSnapshot]:
        # Module attribute lookup at call time (keeps monkeypatch in tests working).
        return await health_snapshot.build_thesis_health_snapshots(
            session,
            user_id=user_id,
            ticker_context_service=ticker_context_service,
            quote_service=quote_service,
        )

    async def active_theses(self, session: Any, user_id: str | None) -> list[ActiveThesisBrief]:
        theses = await thesis_service.ThesisService(session).list_active(user_id=user_id)
        return [
            ActiveThesisBrief(
                ticker=getattr(t, "ticker", "?"),
                direction=getattr(t, "direction", ""),
                summary=getattr(t, "summary", ""),
            )
            for t in theses
        ]

    async def recent_lesson_texts(self, session: Any, user_id: str, *, limit: int) -> list[str]:
        svc = lesson_service.LessonService(session)
        lessons = await svc.get_recent(user_id=user_id, limit=limit)
        return [getattr(les, "lesson_text", "") or "" for les in lessons]

    async def exit_pattern_block(self, session: Any, user_id: str) -> str:
        svc = lesson_service.LessonService(session)
        summary = await svc.get_pattern_summary(user_id=user_id)
        if not summary:
            return ""
        # get_pattern_summary returns PatternCounter or str — handle both
        if hasattr(summary, "format_for_prompt"):
            return str(summary.format_for_prompt())
        return str(summary) if summary else ""

    async def behavioral_dna_block(self, session: Any, user_id: str) -> str:
        svc = behavioral_dna_service.BehavioralDNAService(session)
        dna = await svc.analyze(user_id)
        return dna.format_for_prompt()

    async def count_active_theses(self, session: Any, user_id: str) -> int:
        result = await session.execute(
            select(Thesis).where(
                Thesis.user_id == user_id,
                Thesis.status == ThesisStatus.ACTIVE,
            )
        )
        return len(result.scalars().all())

    async def recent_decisions(
        self, session: Any, user_id: str, *, limit: int
    ) -> list[DecisionRecord]:
        result = await session.execute(
            select(DecisionLog)
            .where(DecisionLog.user_id == user_id)
            .order_by(DecisionLog.decision_at.desc())
            .limit(limit)
        )
        return [
            DecisionRecord(
                key_lesson=d.key_lesson,
                pattern_detected=d.pattern_detected,
                decision_at=d.decision_at,
                outcome_evaluated_at=d.outcome_evaluated_at,
                has_verdict=d.outcome_verdict is not None,
                is_correct=d.outcome_verdict == OutcomeVerdict.CORRECT,
            )
            for d in result.scalars().all()
        ]
