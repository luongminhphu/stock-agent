"""PortfolioSignalLookup — watchlist adapter for ``portfolio.ports.SignalLookup``.

Owner: watchlist segment.
Consumer: portfolio.PositionSizingService (pyramiding discipline check), wired
through ``platform.bootstrap.get_signal_lookup``.

portfolio may not import watchlist (contract ``portfolio-independent``); this is
the one signal read it needs. Uses the caller's session.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from src.watchlist.repository import SignalEventRepository
from src.watchlist.signal_engine import SignalType


class PortfolioSignalLookup:
    """Stateless; safe to share as a singleton."""

    async def has_recent_breakout(
        self, session: AsyncSession, ticker: str, *, hours: int, user_id: str
    ) -> bool:
        return await SignalEventRepository(session).has_recent_signal(
            ticker, SignalType.BREAKOUT, hours=hours, user_id=user_id
        )
