"""Precedent stories for the board and ticker screens (readmodel side of ``stats.stories``).

Owner: readmodel. Read-only. ``stats_service`` (market.StatsService) is injected by the caller.
Ticker-level evidence comes only from ``BaseRateReport.analogs`` at ``MAIN_HORIZON``; the other
statistics only decide which headlines apply. ``Unavailable`` inputs become ``None``.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date
from typing import Any
from zoneinfo import ZoneInfo

from src.readmodel.position_board import MAIN_HORIZON
from src.stats.common import Unavailable
from src.stats.momentum import ChaseOutcome
from src.stats.stories import BasisInput, Precedent, StoryInputs, build_stories

_ICT = ZoneInfo("Asia/Ho_Chi_Minh")


def precedents_from(report: Any | None) -> list[Precedent]:
    if report is None:
        return []
    return [
        Precedent(
            entry_date=a.entry_date,
            ret=a.returns[MAIN_HORIZON],
            max_drawdown=a.max_drawdown[MAIN_HORIZON],
        )
        for a in report.analogs
        if a.returns.get(MAIN_HORIZON) is not None and a.max_drawdown.get(MAIN_HORIZON) is not None
    ]


async def buy_dates(session: Any, user_id: str) -> dict[str, tuple[date, ...]]:
    """The user's BUY trade days per ticker (upper-case), on the Vietnamese calendar (D-18)."""
    from sqlalchemy import select  # noqa: PLC0415

    from src.portfolio.models import Trade, TradeType  # noqa: PLC0415

    stmt = select(Trade.ticker, Trade.traded_at).where(
        Trade.user_id == user_id, Trade.trade_type == TradeType.BUY
    )
    out: dict[str, list[date]] = {}
    for ticker, ts in (await session.execute(stmt)).all():
        aware = ts if ts.tzinfo else ts.replace(tzinfo=UTC)  # SQLite returns naive UTC
        out.setdefault(ticker.upper(), []).append(aware.astimezone(_ICT).date())
    return {t: tuple(sorted(ds)) for t, ds in out.items()}


def _ok(x: Any) -> Any:
    return None if isinstance(x, Unavailable) else x


def _pe_percentile(valuation: Any) -> float | None:
    if valuation is None:
        return None
    pe = _ok(valuation.fields.get("pe"))
    own = _ok(pe.own) if pe is not None else None
    return None if own is None else own.percentile


class StoryLoader:
    def __init__(self, stats_service: Any) -> None:
        self._stats = stats_service

    async def user_chases(self, buys: dict[str, tuple[date, ...]]) -> list[ChaseOutcome]:
        """Chase-buy outcomes over every ticker the user bought, newest buy first."""
        per_ticker = await asyncio.gather(*(self._stats.chases(t, ds) for t, ds in buys.items()))
        out = [c for cs in per_ticker for c in cs]
        return sorted(out, key=lambda c: c.buy_date, reverse=True)

    async def stories(
        self,
        ticker: str,
        report: Any | None,
        *,
        held: bool,
        pnl: float | None,
        typical_drawdown: float | None,
        position_value: float | None,
        chases: list[ChaseOutcome],
        subject: str | None = None,
        basis: BasisInput | None = None,
    ) -> list[dict[str, Any]]:
        s = self._stats
        calls = [s.momentum(ticker), s.drawdown(ticker), s.valuation(ticker), s.vol_regime(ticker)]
        if position_value:
            calls.append(s.liquidity(ticker, position_value))
        results = [_ok(r) for r in await asyncio.gather(*calls)]
        momentum, drawdown, valuation, vol = results[:4]
        liquidity = results[4] if len(results) > 4 else None
        exit_ = _ok(liquidity.exit) if liquidity is not None else None
        inputs = StoryInputs(
            subject=subject or ticker,
            precedents=precedents_from(report),
            momentum=momentum,
            drawdown=None if drawdown is None else drawdown.current_drawdown,
            drawdown_percentile=None if drawdown is None else drawdown.current_percentile,
            pe_percentile=_pe_percentile(valuation),
            vol_regime=None if vol is None else vol.regime,
            exit_sessions=None if exit_ is None else exit_.sessions,
            held=held,
            pnl=pnl,
            typical_drawdown=typical_drawdown,
            chases=chases,
            basis=basis,
        )
        return [story.model_dump(mode="json") for story in build_stories(inputs)]
