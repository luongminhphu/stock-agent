"""Load stored market data into the inputs of ``src.stats`` (market -> stats, never back).

- ``load_price_frames``: ``market_daily_candles`` (VCI, already adjusted by the source) ->
  ``PriceFrame`` per ticker, one query for the whole basket.
- ``frame_from_candles``: candles from ``OHLCVService.get_candles`` -> ``PriceFrame``.
- ``check_price_adjustment``: cross-check a stored series against ``market_corporate_actions``.
- ``pit_from_points``: base-rate fundamentals -> point-in-time fundamentals.

Callers pass an ``AsyncSession`` and own its lifetime; nothing here writes.

Owner: market segment.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.market.baserate import FundamentalPoint
from src.market.corporate_actions import CorporateActionRepository
from src.market.models import DailyCandle
from src.stats.adjust import DataWarning, cross_check
from src.stats.frame import PriceFrame
from src.stats.pit import FundamentalSnapshot, PitFundamentals

CANDLE_SOURCE = "vci"
MAX_TICKERS = 200


async def load_price_frames(
    session: AsyncSession,
    tickers: Sequence[str],
    *,
    start: date | None = None,
    end: date | None = None,
) -> dict[str, PriceFrame]:
    """Stored daily candles as adjusted PriceFrames; tickers without rows are absent."""
    wanted = sorted({t.upper() for t in tickers})
    if not wanted:
        return {}
    if len(wanted) > MAX_TICKERS:
        raise ValueError(f"at most {MAX_TICKERS} tickers per call")
    stmt = select(
        DailyCandle.ticker,
        DailyCandle.date,
        DailyCandle.open,
        DailyCandle.high,
        DailyCandle.low,
        DailyCandle.close,
        DailyCandle.volume,
    ).where(DailyCandle.ticker.in_(wanted))
    if start is not None:
        stmt = stmt.where(DailyCandle.date >= start)
    if end is not None:
        stmt = stmt.where(DailyCandle.date <= end)
    stmt = stmt.order_by(DailyCandle.ticker, DailyCandle.date)
    rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ticker, day, o, h, low, c, v in (await session.execute(stmt)).all():
        if c and c > 0:  # a zero close would be a bad bar; PriceFrame rejects it
            rows[ticker].append(
                {"date": day, "open": o, "high": h, "low": low, "close": c, "volume": v}
            )
    return {
        t: PriceFrame.from_records(t, recs, source=CANDLE_SOURCE, adjusted=True)
        for t, recs in rows.items()
    }


def frame_from_candles(ticker: str, candles: Iterable[Any]) -> PriceFrame | None:
    """Daily candles (``date, open, high, low, close, volume``) as an adjusted PriceFrame.

    Bars with a missing or non-positive close are dropped (PriceFrame rejects them);
    no usable bar -> None.
    """
    recs = [
        {
            "date": c.date,
            "open": c.open,
            "high": c.high,
            "low": c.low,
            "close": c.close,
            "volume": c.volume,
        }
        for c in candles
        if c.close and c.close > 0
    ]
    if not recs:
        return None
    return PriceFrame.from_records(ticker.upper(), recs, source=CANDLE_SOURCE, adjusted=True)


async def load_price_frame(
    session: AsyncSession, ticker: str, *, start: date | None = None, end: date | None = None
) -> PriceFrame | None:
    frames = await load_price_frames(session, [ticker], start=start, end=end)
    return frames.get(ticker.upper())


async def check_price_adjustment(session: AsyncSession, ticker: str) -> list[DataWarning]:
    """Data warnings where the stored (source-adjusted) series disagrees with known events."""
    frame = await load_price_frame(session, ticker)
    if frame is None:
        return []
    actions = await CorporateActionRepository(session).list_for(ticker)
    return cross_check(frame, actions)


def pit_from_points(points: Iterable[FundamentalPoint]) -> PitFundamentals:
    """Base-rate fundamentals (P/E, EPS growth with an estimated publication date) as PIT."""
    snaps = []
    for p in points:
        values = {"pe": p.pe, "eps_growth_yoy": p.eps_growth_yoy}
        snaps.append(
            FundamentalSnapshot(
                published_on=p.published_on,
                values={k: float(v) for k, v in values.items() if v is not None},
            )
        )
    return PitFundamentals(snaps)
