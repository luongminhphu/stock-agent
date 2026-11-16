"""PortfolioHistoryQuery — one timeline of position changes for adapters.

Owner: readmodel segment (read-only).

Merges trades (BUY / SELL / ADJUST) with direct position-edit audit rows into a
single newest-first timeline. Previously assembled inside ``api/routes/portfolio.py``
(audit A-05, plan §3.1); the api and any other adapter now share this one source.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from src.portfolio.repository import PortfolioRepository


@dataclass(frozen=True)
class TimelineEntry:
    """One row of the position-change timeline (trade or direct edit)."""

    trade_id: int
    position_id: int
    ticker: str
    trade_type: str  # buy | sell | adjust | edit
    qty: float
    price: float
    realized_pnl: float | None
    note: str | None
    traded_at: str  # ISO-8601, "" when unknown


def _edit_note(old_qty: float, new_qty: float, old_avg: float, new_avg: float) -> str:
    return (
        f"Sửa trực tiếp: {old_qty:,.0f} → {new_qty:,.0f} cp · "
        f"Avg cost {old_avg:,.0f} → {new_avg:,.0f}"
    )


class PortfolioHistoryQuery:
    """Read-only timeline of trades and direct edits for one user."""

    def __init__(self, session: AsyncSession) -> None:
        self._repo = PortfolioRepository(session)

    async def timeline(
        self, user_id: str, ticker: str | None = None, limit: int = 50
    ) -> list[TimelineEntry]:
        """Return at most ``limit`` entries, newest first, optionally for one ticker."""
        trades = await self._repo.list_trades(user_id, ticker=ticker, limit=limit)
        edits = await self._repo.list_position_edits(user_id, ticker=ticker, limit=limit)

        items = [
            TimelineEntry(
                trade_id=t.id,
                position_id=t.position_id,
                ticker=t.ticker,
                trade_type=str(t.trade_type).lower(),
                qty=t.qty,
                price=t.price,
                realized_pnl=t.realized_pnl,
                note=t.note,
                traded_at=t.traded_at.isoformat() if t.traded_at else "",
            )
            for t in trades
        ]
        items += [
            TimelineEntry(
                trade_id=e.id,
                position_id=e.position_id,
                ticker=e.ticker,
                trade_type="edit",
                qty=e.new_qty,
                price=e.new_avg_cost,
                realized_pnl=None,
                note=_edit_note(e.old_qty, e.new_qty, e.old_avg_cost, e.new_avg_cost),
                traded_at=e.edited_at.isoformat() if e.edited_at else "",
            )
            for e in edits
        ]
        # Re-sort after merging the two sources, then truncate.
        items.sort(key=lambda i: i.traded_at, reverse=True)
        return items[:limit]
