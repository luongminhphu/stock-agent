"""Decision log: win rate, expectancy, holding time, same cash flows into a benchmark."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from pydantic import ValidationError

from src.stats.common import Unavailable
from src.stats.decisions import BenchmarkComparison, ClosedTrade, analyze_decisions
from tests.stats.factories import assert_plain_summary, frame_from_closes

TRADES = [
    # Long, +2.000 x 100 = +200.000; held 32 days.
    ClosedTrade(
        ticker="AAA",
        entry_date=date(2020, 1, 2),
        exit_date=date(2020, 2, 3),
        entry_price=10_000,
        exit_price=12_000,
        qty=100,
    ),
    # Long, −2.000 x 50 − 1.000 fees = −101.000; held 47 days.
    ClosedTrade(
        ticker="BBB",
        entry_date=date(2020, 1, 15),
        exit_date=date(2020, 3, 2),
        entry_price=20_000,
        exit_price=18_000,
        qty=50,
        fees=1_000,
    ),
    # Short, (20.000 − 19.000) x 10 = +10.000; held 7 days.
    ClosedTrade(
        ticker="CCC",
        side="short",
        entry_date=date(2020, 2, 3),
        exit_date=date(2020, 2, 10),
        entry_price=20_000,
        exit_price=19_000,
        qty=10,
    ),
]


def _benchmark():
    rows = {
        "2020-01-02": 1000.0,
        "2020-01-15": 1050.0,
        "2020-02-03": 1100.0,
        "2020-02-07": 1120.0,
        "2020-03-02": 900.0,
        "2020-03-31": 950.0,
    }
    idx = pd.DatetimeIndex(list(rows), name="date")
    return frame_from_closes(list(rows.values()), ticker="VNINDEX", index=idx)


def test_trade_metrics_by_hand():
    rep = analyze_decisions(TRADES)
    assert [t.pnl for t in TRADES] == [200_000, -101_000, 10_000]
    assert (rep.n_trades, rep.wins) == (3, 2)
    assert rep.win_rate == pytest.approx(2 / 3)
    assert rep.expectancy == pytest.approx(109_000 / 3)
    assert rep.expectancy_return == pytest.approx((0.2 + -101_000 / 1_000_000 + 0.05) / 3)
    assert rep.avg_win == pytest.approx(105_000) and rep.avg_loss == pytest.approx(-101_000)
    assert rep.avg_hold_winners == pytest.approx((32 + 7) / 2)
    assert rep.avg_hold_losers == pytest.approx(47)
    assert rep.disposition_effect
    assert isinstance(rep.benchmark, Unavailable)
    assert rep.warnings()
    assert_plain_summary(rep.plain_summary())


def test_same_cash_flows_into_benchmark_by_hand():
    rep = analyze_decisions(TRADES, benchmark=_benchmark(), benchmark_name="VN-Index")
    b = rep.benchmark
    assert isinstance(b, BenchmarkComparison)
    # Costs 1.000.000, 1.000.000, 200.000. Benchmark as of each date (10/02 -> close of 07/02):
    # 1e6*(1100/1000-1) + 1e6*(900/1050-1) + 2e5*(1120/1100-1).
    expected = 1e6 * 0.1 + 1e6 * (900 / 1050 - 1) + 2e5 * (1120 / 1100 - 1)
    assert b.benchmark_pnl == pytest.approx(expected)
    assert b.invested == pytest.approx(2_200_000)
    assert b.trades_pnl == pytest.approx(109_000)
    assert b.trades_return == pytest.approx(109_000 / 2_200_000)
    assert (b.n_trades, b.n_excluded) == (3, 0)
    text = rep.plain_summary()
    assert_plain_summary(text)
    assert "VN-Index" in text


def test_trades_outside_benchmark_history_are_excluded():
    early = ClosedTrade(
        ticker="X",
        entry_date=date(2019, 6, 3),
        exit_date=date(2019, 7, 1),
        entry_price=10_000,
        exit_price=10_500,
        qty=10,
    )
    late = ClosedTrade(
        ticker="Y",
        entry_date=date(2020, 3, 2),
        exit_date=date(2020, 6, 1),
        entry_price=10_000,
        exit_price=10_500,
        qty=10,
    )
    rep = analyze_decisions([*TRADES, early, late], benchmark=_benchmark())
    assert isinstance(rep.benchmark, BenchmarkComparison)
    assert rep.benchmark.n_excluded == 2
    only_early = analyze_decisions([early], benchmark=_benchmark())
    assert isinstance(only_early.benchmark, Unavailable)
    assert_plain_summary(only_early.plain_summary())


def test_validation():
    with pytest.raises(ValidationError):
        ClosedTrade(
            ticker="X",
            entry_date=date(2020, 2, 1),
            exit_date=date(2020, 1, 1),
            entry_price=1,
            exit_price=1,
            qty=1,
        )
    with pytest.raises(ValidationError):
        ClosedTrade(
            ticker="X",
            entry_date=date(2020, 1, 1),
            exit_date=date(2020, 1, 1),
            entry_price=0,
            exit_price=1,
            qty=1,
        )
    with pytest.raises(ValueError):
        analyze_decisions([])
