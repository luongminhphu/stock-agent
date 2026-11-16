"""Portfolio read-side for the AI context (contract ``ai-no-domain``).

Owner: portfolio segment.

The ``ai`` segment must not import portfolio. ``src/ai/context_ports.py`` declares a
``PortfolioContextSource`` Protocol and ``platform.bootstrap`` injects this implementation.
This module does NOT import ``ai`` (contract ``portfolio-independent``): it satisfies the
port structurally.

Returns ``PortfolioContext`` (already an ORM-free DTO) or ``PositionExposure`` rows. Read-only;
errors propagate to the AI-side caller, which owns SAVEPOINT/logging/fallback.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from src.portfolio import get_portfolio_context
from src.portfolio.models import PortfolioContext, Position


@dataclass(frozen=True)
class PositionExposure:
    """Cost-basis inputs of one open position (no live price — market owns prices)."""

    sector: str | None
    qty: float | None
    avg_cost: float | None


class PortfolioAIContextSource:
    """Stateless provider; every method takes the caller's session (same transaction)."""

    async def portfolio_context(self, session: Any, user_id: str) -> PortfolioContext:
        return await get_portfolio_context(session, user_id)

    async def open_position_exposures(self, session: Any, user_id: str) -> list[PositionExposure]:
        # Position.is_open is a Python @property (closed_at IS NULL AND qty > 0)
        # — not a mapped column, so it cannot be used in a WHERE clause.
        # Expand the predicate explicitly using the underlying columns.
        result = await session.execute(
            select(Position).where(
                Position.user_id == user_id,
                Position.closed_at.is_(None),
                Position.qty > 0,
            )
        )
        return [
            PositionExposure(
                sector=getattr(pos, "sector", None),
                qty=pos.qty,
                avg_cost=pos.avg_cost,
            )
            for pos in result.scalars().all()
        ]
