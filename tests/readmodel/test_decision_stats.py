"""readmodel.decision_stats — decision log of real closed trades in the two-layer shape (2G)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.market.stats_service import DecisionStats
from src.portfolio.round_trips import RoundTrips
from src.portfolio.service import PortfolioService
from src.readmodel.decision_stats import (
    EMPTY_SUMMARY,
    DecisionStatsQuery,
    decision_stats_out,
)
from src.readmodel.plans_screen import PlansScreenQuery
from src.stats.common import Unavailable
from src.stats.decisions import ClosedTrade, analyze_decisions, benchmark_same_cash_flows
from src.stats.frame import PriceFrame
from src.stats.language import count_sentences, find_forbidden


def frame(name: str, close_of: Any) -> PriceFrame:
    d, rows = date(2026, 1, 1), []
    while d <= date(2026, 2, 10):
        c = close_of(d)
        rows.append({"date": d, "open": c, "high": c, "low": c, "close": c, "volume": 1.0})
        d += timedelta(days=1)
    return PriceFrame.from_records(name, rows)


# VN-Index 1,000 before 10/01, 1,100 from then on; E1VFVN30 flat at 20.
INDEX = frame("VNINDEX", lambda d: 1000.0 if d < date(2026, 1, 10) else 1100.0)
ETF = frame("E1VFVN30", lambda d: 20.0)

TRADES = [
    # +2,000 VND, +20%, held 10 days. Same cash in the index: 10,000 * 10% = +1,000.
    ClosedTrade(
        ticker="FPT", entry_date=date(2026, 1, 5), exit_date=date(2026, 1, 15),
        entry_price=100, exit_price=120, qty=100,
    ),
    # −1,000 VND, −20%, held 30 days. Index: 5,000 * 10% = +500.
    ClosedTrade(
        ticker="HPG", entry_date=date(2026, 1, 5), exit_date=date(2026, 2, 4),
        entry_price=50, exit_price=40, qty=100,
    ),
    # +600 VND, +10%, held 10 days. Index flat over the trade: 0.
    ClosedTrade(
        ticker="VNM", entry_date=date(2026, 1, 10), exit_date=date(2026, 1, 20),
        entry_price=60, exit_price=66, qty=100,
    ),
]  # fmt: skip


class FakeStats:
    def __init__(self, *, fail: bool = False, benchmarks: bool = True) -> None:
        self.fail = fail
        self.benchmarks = benchmarks
        self.seen: list[ClosedTrade] = []

    async def decisions(
        self, trades: Sequence[ClosedTrade], *, as_of: date | None = None
    ) -> DecisionStats | Unavailable:
        if self.fail:
            raise RuntimeError("secret-token-123")
        self.seen = list(trades)
        if not self.benchmarks:
            return DecisionStats(
                report=analyze_decisions(trades),
                etf=Unavailable(reason="Chưa có dữ liệu giá E1VFVN30."),
            )
        return DecisionStats(
            report=analyze_decisions(trades, benchmark=INDEX),
            etf=benchmark_same_cash_flows(trades, ETF, "E1VFVN30"),
        )


def all_text(out: dict[str, Any]) -> list[str]:
    return [out["summary"], *out["detail"], *out["warnings"]]


async def test_win_rate_expectancy_holding_and_dca() -> None:
    result = await FakeStats().decisions(TRADES)
    out = decision_stats_out(RoundTrips(closed=TRADES), result)

    assert out["available"] is True
    assert (out["n"], out["wins"]) == (3, 2)
    assert out["frequency"] == "2/3 lệnh có lãi"
    assert "2/3 lệnh" in out["summary"]
    assert "Win rate: 2/3 lệnh (67%)." in out["detail"]
    assert out["win_rate"] == pytest.approx(2 / 3)
    assert out["expectancy"] == pytest.approx((2000 - 1000 + 600) / 3)
    assert out["expectancy_return"] == pytest.approx((0.2 - 0.2 + 0.1) / 3)
    assert out["avg_hold_winners_days"] == pytest.approx(10)
    assert out["avg_hold_losers_days"] == pytest.approx(30)
    assert out["losers_held_longer"] is True
    assert any("lệnh lỗ được giữ lâu hơn" in line for line in out["detail"])
    assert out["period"] == {"start": date(2026, 1, 5), "end": date(2026, 2, 4)}

    vni, etf = out["benchmarks"]
    assert (vni["name"], vni["available"], vni["n_trades"]) == ("VN-Index", True, 3)
    assert vni["invested"] == pytest.approx(21_000)
    assert vni["trades_pnl"] == pytest.approx(1_600)
    assert vni["benchmark_pnl"] == pytest.approx(1_500)
    assert vni["benchmark_return"] == pytest.approx(1_500 / 21_000)
    assert (etf["name"], etf["available"], etf["benchmark_pnl"]) == ("E1VFVN30", True, 0)
    assert any(line.startswith("So với E1VFVN30 cùng dòng tiền") for line in out["detail"])

    assert out["warnings"] and "kém tin cậy" in out["warnings"][0]  # n < 30
    assert count_sentences(out["summary"]) <= 2
    assert all(not find_forbidden(t) for t in all_text(out))


async def test_benchmarks_unavailable_are_reported_plainly() -> None:
    result = await FakeStats(benchmarks=False).decisions(TRADES)
    out = decision_stats_out(RoundTrips(closed=TRADES), result)
    vni, etf = out["benchmarks"]
    assert vni["available"] is False and vni["reason"]
    assert etf == {**etf, "available": False, "reason": "Chưa có dữ liệu giá E1VFVN30."}
    assert "So với E1VFVN30: Chưa có dữ liệu giá E1VFVN30." in out["detail"]


def test_empty_history_is_one_plain_sentence() -> None:
    out = decision_stats_out(RoundTrips(closed=[]), None)
    assert out["available"] is False
    assert out["summary"] == EMPTY_SUMMARY
    assert count_sentences(out["summary"]) == 1
    assert (out["n"], out["detail"], out["benchmarks"]) == (0, [], [])
    assert not find_forbidden(out["summary"])


def test_unavailable_from_stats_service_uses_its_reason() -> None:
    reason = "Chưa có giao dịch nào đã đóng trước ngày tính."
    out = decision_stats_out(RoundTrips(closed=TRADES), Unavailable(reason=reason))
    assert out["available"] is False and out["summary"] == reason


def test_unmatched_sells_are_warned() -> None:
    out = decision_stats_out(RoundTrips(closed=[], unmatched_sell_qty=1500), None)
    assert out["warnings"] == [
        "Có 1.500 cổ phiếu đã bán không khớp với lệnh mua nào trong lịch sử "
        "(thường do sửa vị thế bằng tay) nên không được tính."
    ]


async def test_query_reads_owner_trades_and_calls_stats(engine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        svc = PortfolioService(s, trade_fee_pct=0, sell_tax_pct=0)
        await svc.buy("u1", "FPT", 100, 100_000)
        await svc.sell("u1", "FPT", 40, 110_000)
        await svc.sell("u1", "FPT", 60, 90_000)
        await svc.buy("u2", "HPG", 100, 20_000)
        await svc.sell("u2", "HPG", 100, 30_000)
        await s.commit()

    stats = FakeStats(benchmarks=False)
    out = await DecisionStatsQuery(factory, stats).run("u1")
    assert [(t.ticker, t.qty) for t in stats.seen] == [("FPT", 40), ("FPT", 60)]
    assert out["frequency"] == "1/2 lệnh có lãi"
    # Fees come from settings (0.25% per side + 0.1% sell tax), as in PortfolioService:
    # lot 40: 10,000 + 15,400; lot 60: 15,000 + 18,900.
    fees = (
        40 * 100_000 * 0.0025 + 40 * 110_000 * 0.0035 + 60 * 100_000 * 0.0025 + 60 * 90_000 * 0.0035
    )
    assert out["expectancy"] == pytest.approx((400_000 - 600_000 - fees) / 2)


async def test_query_without_trades_skips_stats(engine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    stats = FakeStats(fail=True)  # would raise if called
    out = await DecisionStatsQuery(factory, stats).run("u1")
    assert out["summary"] == EMPTY_SUMMARY


class Screen(PlansScreenQuery):
    async def _plans(self, user_id: str) -> list[Any]:
        return []

    async def _journal(self, user_id: str) -> list[Any]:
        return []

    async def _accuracy(self, user_id: str) -> Any:
        return None


async def test_plans_screen_adds_decision_stats_only_when_injected(engine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    data, partial = await Screen(factory).run("u1")
    assert "decision_stats" not in data and partial == []

    data, partial = await Screen(factory, FakeStats()).run("u1")
    assert partial == [] and data["decision_stats"]["summary"] == EMPTY_SUMMARY


async def test_plans_screen_decision_stats_failure_is_partial(engine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        svc = PortfolioService(s, trade_fee_pct=0, sell_tax_pct=0)
        await svc.buy("u1", "FPT", 100, 100_000)
        await svc.sell("u1", "FPT", 100, 110_000)
        await s.commit()
    data, partial = await Screen(factory, FakeStats(fail=True)).run("u1")
    assert partial == ["decision_stats"]
    assert data["decision_stats"] is None
    assert "secret-token" not in repr(data)
