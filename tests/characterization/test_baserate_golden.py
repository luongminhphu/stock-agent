"""Characterization: market.baserate (tiền lệ, xác suất lãi, path stats, track record)."""

from __future__ import annotations

from datetime import date

import pytest

from src.market.baserate import FundamentalPoint, analyze, market_regimes, track_record
from src.market.baserate_actions import next_step
from tests.characterization.data import make_bars
from tests.characterization.golden import assert_golden

MARKET = make_bars(seed=1, start_price=600.0)  # index-like series


def _fundamentals(seed: int) -> list[FundamentalPoint]:
    pts = []
    for i, y in enumerate(range(2015, 2026)):
        for q, m in enumerate((2, 5, 8, 11)):
            k = (seed * 7 + i * 4 + q) % 23
            pts.append(
                FundamentalPoint(
                    published_on=date(y, m, 15),
                    pe=8.0 + k * 0.9,
                    eps_growth_yoy=(k - 9) / 40,
                )
            )
    return pts


@pytest.mark.parametrize("seed", [11, 23, 47])
def test_analyze_default(seed):
    bars = make_bars(seed)
    rep = analyze(f"T{seed}", bars, _fundamentals(seed), market_bars=MARKET)
    assert_golden(f"baserate_analyze_{seed}", rep)


@pytest.mark.parametrize(("stop", "target"), [(0.08, 0.15), (0.12, 0.08), (None, 0.2)])
def test_analyze_with_plan_levels(stop, target):
    bars = make_bars(23)
    rep = analyze(
        "T23", bars, _fundamentals(23), market_bars=MARKET, stop_pct=stop, target_pct=target
    )
    assert_golden(f"baserate_analyze_levels_{stop}_{target}", rep)


def test_analyze_short_history_is_insufficient():
    rep = analyze("SHORT", make_bars(5, n=300))
    assert_golden("baserate_analyze_short", rep)


def test_analyze_without_fundamentals_or_market():
    assert_golden("baserate_analyze_bare_47", analyze("T47", make_bars(47)))


def test_market_regimes():
    assert_golden("baserate_market_regimes", market_regimes(MARKET)[-300:])


def test_track_record():
    rec = track_record("T11", make_bars(11), _fundamentals(11), market_bars=MARKET, step=40)
    assert_golden("baserate_track_record_11", rec)


@pytest.mark.parametrize("seed", [11, 23, 47])
def test_next_step(seed):
    rep = analyze(
        f"T{seed}",
        make_bars(seed),
        _fundamentals(seed),
        market_bars=MARKET,
        stop_pct=0.1,
        target_pct=0.15,
    )
    assert_golden(
        f"baserate_next_step_{seed}",
        {"holding": next_step(rep, holding=True), "not_holding": next_step(rep, holding=False)},
    )
