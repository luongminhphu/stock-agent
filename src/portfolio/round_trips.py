"""Closed round trips from the owner's real trades (decision log input for ``stats.decisions``).

Owner: portfolio. Read-only: no writes, no events.

Pairing rules (FIFO, long only — the stock book has no shorts):

- Trades are grouped by (ticker, position_id) and replayed in order (traded_at, id).
- BUY opens a lot: qty at the traded price, buy fee = price * qty * trade_fee_pct (the same fee
  ``PortfolioService.buy`` folds into avg_cost).
- SELL closes the oldest lots first. A sell that spans several lots gives one ``ClosedTrade``
  per lot; a lot that is only partly sold is split, and its buy fee is split pro rata by qty.
  Sell costs = price * qty * (trade_fee_pct + sell_tax_pct), as in ``PortfolioService.sell``.
- ADJUST (stock dividend / split, ``PortfolioService.adjust_for_stock_event``) records the bonus
  shares: ratio = bonus / qty held. Every open lot gets qty * (1 + ratio) and
  price / (1 + ratio); its buy fee and entry date are unchanged (cost preserving).
- A sell with no open lot left (history entered by ``edit_position`` without trades) is not
  paired; its qty is counted in ``unmatched_sell_qty``.

FIFO and the average-cost P&L stored on SELL trades give the same total once a position is
fully closed; per trade they differ (FIFO keeps each lot's own entry price and date, which the
holding-time statistics need).

Dates are the Asia/Ho_Chi_Minh calendar date of ``traded_at``.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from src.platform.config import get_settings
from src.platform.logging import get_logger
from src.portfolio.models import TradeType
from src.portfolio.repository import PortfolioRepository
from src.stats.decisions import ClosedTrade

logger = get_logger(__name__)

_ICT = ZoneInfo("Asia/Ho_Chi_Minh")
_EPS = 1e-9
MAX_TRADES = 20_000

FillKind = Literal["buy", "sell", "adjust"]


@dataclass(frozen=True)
class Fill:
    """One stock trade as the pairing sees it (plain values, safe outside a session)."""

    ticker: str
    kind: FillKind
    qty: float
    price: float
    day: date
    position_id: int | None = None


@dataclass(frozen=True)
class RoundTrips:
    closed: list[ClosedTrade]
    unmatched_sell_qty: float = 0.0
    open_lots: int = 0


@dataclass
class _Lot:
    day: date
    qty: float
    price: float
    fee: float  # buy fee still attached to the remaining qty


@dataclass
class _Book:
    lots: deque[_Lot] = field(default_factory=deque)

    def held(self) -> float:
        return sum(lot.qty for lot in self.lots)


def pair_round_trips(
    fills: Iterable[Fill], *, trade_fee_pct: float, sell_tax_pct: float
) -> RoundTrips:
    """FIFO-pair ``fills`` (already in execution order) into closed round trips."""
    books: dict[tuple[str, int | None], _Book] = {}
    closed: list[ClosedTrade] = []
    unmatched = 0.0
    for f in fills:
        if f.qty <= _EPS:
            continue
        ticker = f.ticker.upper()
        book = books.setdefault((ticker, f.position_id), _Book())
        if f.kind == "buy":
            if f.price <= 0:
                continue
            book.lots.append(_Lot(f.day, f.qty, f.price, f.price * f.qty * trade_fee_pct))
        elif f.kind == "adjust":
            held = book.held()
            if held <= _EPS:
                continue
            factor = 1.0 + f.qty / held
            for lot in book.lots:
                lot.qty *= factor
                lot.price /= factor
        else:
            left = f.qty
            while left > _EPS and book.lots:
                lot = book.lots[0]
                q = min(left, lot.qty)
                buy_fee = lot.fee * (q / lot.qty)
                sell_cost = f.price * q * (trade_fee_pct + sell_tax_pct)
                closed.append(
                    ClosedTrade(
                        ticker=ticker,
                        entry_date=lot.day,
                        exit_date=f.day,
                        entry_price=lot.price,
                        exit_price=f.price,
                        qty=q,
                        fees=buy_fee + sell_cost,
                    )
                )
                lot.qty -= q
                lot.fee -= buy_fee
                left -= q
                if lot.qty <= _EPS:
                    book.lots.popleft()
            if left > _EPS:
                unmatched += left
    return RoundTrips(
        closed=closed,
        unmatched_sell_qty=unmatched,
        open_lots=sum(len(b.lots) for b in books.values()),
    )


def ict_day(ts: datetime) -> date:
    """Calendar date in Asia/Ho_Chi_Minh; naive timestamps (SQLite) are taken as UTC."""
    aware = ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)
    return aware.astimezone(_ICT).date()


_KIND: dict[TradeType, FillKind] = {
    TradeType.BUY: "buy",
    TradeType.SELL: "sell",
    TradeType.ADJUST: "adjust",
}


class RoundTripService:
    """Read-side: the owner's closed stock round trips from the trades table."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        trade_fee_pct: float | None = None,
        sell_tax_pct: float | None = None,
    ) -> None:
        self._repo = PortfolioRepository(session)
        s = get_settings()
        self._fee = trade_fee_pct if trade_fee_pct is not None else s.trade_fee_pct
        self._tax = sell_tax_pct if sell_tax_pct is not None else s.sell_tax_pct

    async def closed_trades(self, user_id: str) -> RoundTrips:
        trades = await self._repo.list_trades_chronological(user_id, limit=MAX_TRADES)
        if len(trades) >= MAX_TRADES:
            logger.warning("portfolio.round_trips.truncated", user_id=user_id, limit=MAX_TRADES)
        fills = [
            Fill(
                ticker=t.ticker,
                kind=_KIND[t.trade_type],
                qty=t.qty,
                price=t.price,
                day=ict_day(t.traded_at),
                position_id=t.position_id,
            )
            for t in trades
            if t.trade_type in _KIND
        ]
        return pair_round_trips(fills, trade_fee_pct=self._fee, sell_tax_pct=self._tax)
