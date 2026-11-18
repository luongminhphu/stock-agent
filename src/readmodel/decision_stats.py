"""Decision-log statistics of the owner's real closed trades (part of the "Kế hoạch" screen).

Owner: readmodel. Read-only. Trades are paired by ``portfolio.round_trips`` (FIFO, fees and
stock adjustments included); the numbers come from ``market.StatsService.decisions`` (VN-Index
and E1VFVN30 with the same cash flows), which the caller injects — readmodel never resolves it.

Output, two layers (``decision_stats_out``):
  summary   ≤ 2 sentences, checked by ``stats.common.summary`` (sentence cap + plain language)
  detail    number lines (win rate as "x/n lệnh", expectancy, holding time, benchmarks)
  warnings  small sample (< 30 trades), sells that matched no buy
plus the raw numbers for the UI (ratios as fractions, money in VND, days as calendar days).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from typing import Any, Protocol

from src.portfolio.round_trips import RoundTrips, RoundTripService
from src.stats.common import Unavailable, money, summary
from src.stats.decisions import BenchmarkComparison, ClosedTrade, DecisionReport
from src.stats.language import check_plain_language

EMPTY_SUMMARY = "Chưa có lệnh nào đã đóng nên chưa có thống kê nhật ký giao dịch."
ETF_NAME = "E1VFVN30"


class DecisionStatsSource(Protocol):
    """``market.stats_service.StatsService.decisions`` (injected by the api route / bot)."""

    async def decisions(
        self, trades: Sequence[ClosedTrade], *, as_of: date | None = None
    ) -> Any: ...


def _benchmark_out(name: str, cmp: BenchmarkComparison | Unavailable) -> dict[str, Any]:
    if isinstance(cmp, BenchmarkComparison):
        return {
            "name": cmp.benchmark,
            "available": True,
            "reason": None,
            "n_trades": cmp.n_trades,
            "n_excluded": cmp.n_excluded,
            "invested": cmp.invested,
            "trades_pnl": cmp.trades_pnl,
            "benchmark_pnl": cmp.benchmark_pnl,
            "trades_return": cmp.trades_return,
            "benchmark_return": cmp.benchmark_return,
        }
    return {
        "name": name,
        "available": False,
        "reason": cmp.reason,
        "n_trades": 0,
        "n_excluded": 0,
        "invested": None,
        "trades_pnl": None,
        "benchmark_pnl": None,
        "trades_return": None,
        "benchmark_return": None,
    }


def _etf_line(cmp: BenchmarkComparison | Unavailable) -> str:
    if isinstance(cmp, BenchmarkComparison):
        return (
            f"So với {cmp.benchmark} cùng dòng tiền ({cmp.n_trades} lệnh, bỏ {cmp.n_excluded}): "
            f"{money(cmp.benchmark_pnl)} so với {money(cmp.trades_pnl)} trên "
            f"{money(cmp.invested)} đã giải ngân."
        )
    return f"So với {ETF_NAME}: {cmp.reason}"


def _unmatched_warning(trips: RoundTrips) -> list[str]:
    if trips.unmatched_sell_qty <= 0:
        return []
    qty = f"{round(trips.unmatched_sell_qty):,}".replace(",", ".")
    return [
        f"Có {qty} cổ phiếu đã bán không khớp với lệnh mua nào trong lịch sử "
        "(thường do sửa vị thế bằng tay) nên không được tính."
    ]


def _empty(text: str, trips: RoundTrips) -> dict[str, Any]:
    return {
        "available": False,
        "summary": summary(text),
        "detail": [],
        "warnings": _unmatched_warning(trips),
        "n": 0,
        "wins": 0,
        "frequency": None,
        "win_rate": None,
        "expectancy": None,
        "expectancy_return": None,
        "avg_win": None,
        "avg_loss": None,
        "avg_hold_winners_days": None,
        "avg_hold_losers_days": None,
        "losers_held_longer": None,
        "period": None,
        "benchmarks": [],
        "unmatched_sell_qty": trips.unmatched_sell_qty,
    }


def decision_stats_out(trips: RoundTrips, result: Any) -> dict[str, Any]:
    """Two-layer payload from the pairing and ``StatsService.decisions`` (or ``Unavailable``)."""
    if not trips.closed:
        return _empty(EMPTY_SUMMARY, trips)
    if isinstance(result, Unavailable):
        return _empty(result.reason, trips)
    report: DecisionReport = result.report
    etf: BenchmarkComparison | Unavailable = result.etf
    detail = [*report.detail_lines(), _etf_line(etf)]
    warnings = [*report.warnings(), *_unmatched_warning(trips)]
    for line in (*detail, *warnings):
        check_plain_language(line)
    return {
        "available": True,
        "summary": summary(report.plain_summary()),
        "detail": detail,
        "warnings": warnings,
        "n": report.n_trades,
        "wins": report.wins,
        "frequency": f"{report.wins}/{report.n_trades} lệnh có lãi",
        "win_rate": report.win_rate,
        "expectancy": report.expectancy,
        "expectancy_return": report.expectancy_return,
        "avg_win": report.avg_win,
        "avg_loss": report.avg_loss,
        "avg_hold_winners_days": report.avg_hold_winners,
        "avg_hold_losers_days": report.avg_hold_losers,
        "losers_held_longer": report.disposition_effect,
        "period": {"start": report.period.start, "end": report.period.end},
        "benchmarks": [
            _benchmark_out("VN-Index", report.benchmark),
            _benchmark_out(ETF_NAME, etf),
        ],
        "unmatched_sell_qty": trips.unmatched_sell_qty,
    }


class DecisionStatsQuery:
    """Owner's closed trades → ``StatsService.decisions`` → two-layer payload.

    The trades are read in their own session, closed before the price fetch (D-22).
    """

    def __init__(self, session_factory: Callable[[], Any], stats_service: DecisionStatsSource):
        self._sessions = session_factory
        self._stats = stats_service

    async def run(self, user_id: str, *, as_of: date | None = None) -> dict[str, Any]:
        async with self._sessions() as session:
            trips = await RoundTripService(session).closed_trades(user_id)
        if not trips.closed:
            return decision_stats_out(trips, None)
        result = await self._stats.decisions(trips.closed, as_of=as_of)
        return decision_stats_out(trips, result)
