"""Ports — the narrow lookups portfolio needs from other segments.

Owner: portfolio segment.

portfolio must not import thesis / watchlist (import-linter contract
``portfolio-independent``). When a portfolio service needs data owned by those
segments it depends on one of the Protocols below instead. The owning segment
implements the adapter (``src.thesis.portfolio_lookup``,
``src.watchlist.portfolio_signal_lookup``) and ``src.platform.bootstrap`` wires
it; services take the port as an optional constructor argument and fall back to
the bootstrap getter at call time, so existing callers keep working.

Adapters are stateless: every method receives the caller's ``AsyncSession`` so
reads and writes stay inside the caller's unit of work (same identity map, same
transaction) exactly as the previous direct queries did.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, cast

from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True)
class ActiveThesisRef:
    """The fields of an active thesis that portfolio reads."""

    id: int
    stop_loss: float | None


class ThesisLookup(Protocol):
    """Thesis data and side effects portfolio needs (implemented by thesis)."""

    async def get_status(self, session: AsyncSession, thesis_id: int) -> str | None:
        """Return the thesis status value (e.g. ``"active"``), or None if missing."""
        ...

    async def get_active(
        self, session: AsyncSession, user_id: str, ticker: str
    ) -> ActiveThesisRef | None:
        """Return the most recent ACTIVE thesis for (user_id, ticker), or None."""
        ...

    async def record_actual_entry_price(
        self,
        session: AsyncSession,
        *,
        thesis_id: int,
        user_id: str,
        actual_price: float,
    ) -> None:
        """Set ``actual_entry_price`` once (first BUY) on the user's thesis.

        Writes into ``session`` without committing; no-op when the thesis does
        not exist, belongs to another user, or already has the field set.
        """
        ...

    async def log_decision(
        self,
        session: AsyncSession,
        *,
        quote_service: Any,
        user_id: str,
        thesis_id: int | None,
        ticker: str,
        decision_type: str,
        rationale: str,
        execution_price: float | None,
        advice_id: int | None,
    ) -> None:
        """Persist one decision-log entry. May raise; callers soft-fail."""
        ...


class SignalLookup(Protocol):
    """Watchlist signal data portfolio needs (implemented by watchlist)."""

    async def has_recent_breakout(
        self, session: AsyncSession, ticker: str, *, hours: int, user_id: str
    ) -> bool:
        """True if a BREAKOUT signal fired for ticker within ``hours``."""
        ...


def default_thesis_lookup() -> ThesisLookup:
    """The ThesisLookup wired in platform.bootstrap (resolved lazily at call time)."""
    from src.platform.bootstrap import get_thesis_lookup  # noqa: PLC0415

    return cast(ThesisLookup, get_thesis_lookup())


def default_signal_lookup() -> SignalLookup:
    """The SignalLookup wired in platform.bootstrap (resolved lazily at call time)."""
    from src.platform.bootstrap import get_signal_lookup  # noqa: PLC0415

    return cast(SignalLookup, get_signal_lookup())
