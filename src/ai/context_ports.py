"""Ports for domain data that flows INTO the ai segment (contract ``ai-no-domain``).

Owner: ai segment.

The ai layer must not import thesis / portfolio / watchlist / briefing. It declares here,
as Protocols, exactly the read-only data ``ContextBuilder`` and ``InvestorProfileService``
consume. The owning segments implement them structurally (``thesis.ai_context``,
``portfolio.ai_context``) without importing ai; ``platform.bootstrap`` wires them into
``DomainContextSources`` and callers receive it via constructor injection.

Rules:
    - Values crossing the port are plain data (str/int/bool/datetime or DTO dataclasses).
      No ORM objects, no domain services.
    - Every method takes the caller's session so reads share its transaction/SAVEPOINT.
    - Implementations raise on failure; the ai-side caller logs and degrades.
"""

from __future__ import annotations

import datetime
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from src.platform.logging import get_logger

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# DTO views (read-only properties so frozen dataclasses satisfy them)
# ---------------------------------------------------------------------------


class ThesisHealthView(Protocol):
    @property
    def ticker(self) -> str: ...

    @property
    def urgency_flag(self) -> str: ...

    def format_for_prompt(self) -> str: ...


class ActiveThesisView(Protocol):
    @property
    def ticker(self) -> str: ...

    @property
    def direction(self) -> str | None: ...

    @property
    def summary(self) -> str | None: ...


class DecisionView(Protocol):
    @property
    def key_lesson(self) -> str | None: ...

    @property
    def pattern_detected(self) -> str | None: ...

    @property
    def decision_at(self) -> datetime.datetime | None: ...

    @property
    def outcome_evaluated_at(self) -> datetime.datetime | None: ...

    @property
    def has_verdict(self) -> bool: ...

    @property
    def is_correct(self) -> bool: ...


class PositionTickerView(Protocol):
    @property
    def ticker(self) -> str: ...


class PortfolioPromptView(Protocol):
    @property
    def has_positions(self) -> bool: ...

    @property
    def open_positions(self) -> Sequence[PositionTickerView]: ...

    def format_for_prompt(self) -> str: ...


class PositionExposureView(Protocol):
    @property
    def sector(self) -> str | None: ...

    @property
    def qty(self) -> float | None: ...

    @property
    def avg_cost(self) -> float | None: ...


# ---------------------------------------------------------------------------
# Source ports
# ---------------------------------------------------------------------------


class ThesisContextSource(Protocol):
    async def health_snapshots(
        self,
        session: Any,
        user_id: str,
        *,
        ticker_context_service: Any | None,
        quote_service: Any | None,
    ) -> Sequence[ThesisHealthView]: ...

    async def active_theses(
        self, session: Any, user_id: str | None
    ) -> Sequence[ActiveThesisView]: ...

    async def recent_lesson_texts(self, session: Any, user_id: str, *, limit: int) -> list[str]: ...

    async def exit_pattern_block(self, session: Any, user_id: str) -> str: ...

    async def behavioral_dna_block(self, session: Any, user_id: str) -> str: ...

    async def count_active_theses(self, session: Any, user_id: str) -> int: ...

    async def recent_decisions(
        self, session: Any, user_id: str, *, limit: int
    ) -> Sequence[DecisionView]: ...


class PortfolioContextSource(Protocol):
    async def portfolio_context(self, session: Any, user_id: str) -> PortfolioPromptView: ...

    async def open_position_exposures(
        self, session: Any, user_id: str
    ) -> Sequence[PositionExposureView]: ...


@dataclass(frozen=True)
class DomainContextSources:
    """Bundle injected into ContextBuilder / InvestorProfileService."""

    thesis: ThesisContextSource
    portfolio: PortfolioContextSource


class DomainSourcesUnavailableError(RuntimeError):
    """No DomainContextSources could be resolved (bootstrap wiring missing/broken)."""


def resolve_domain_sources() -> DomainContextSources | None:
    """Default sources from the bootstrap container (lazy import: avoids import cycles).

    Returns None when wiring is unavailable; callers then degrade exactly as they do for
    any other fetch failure (log + empty value).
    """
    try:
        from src.platform.bootstrap import get_ai_context_sources
    except Exception as exc:  # pragma: no cover — import failure treated as "no sources"
        logger.warning("ai.context_ports.resolve_failed", error=str(exc))
        return None
    try:
        sources = get_ai_context_sources()
    except Exception as exc:
        logger.warning("ai.context_ports.resolve_failed", error=str(exc))
        return None
    return sources if isinstance(sources, DomainContextSources) else None


def require_sources(sources: DomainContextSources | None) -> DomainContextSources:
    """Return ``sources`` or raise (inside the caller's try → existing degrade path)."""
    if sources is None:
        raise DomainSourcesUnavailableError("domain context sources are not wired")
    return sources
