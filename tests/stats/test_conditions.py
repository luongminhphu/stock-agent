"""Declarative conditions: JSON contract, values, and no look-ahead."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from src.stats import (
    And,
    ConditionError,
    DrawdownFromHigh,
    EvalContext,
    MarketRegime,
    Not,
    Or,
    PriceVsMA,
    ReturnOver,
    RsiBand,
    ValuationPercentile,
    VolumeRatio,
    condition_to_json,
    parse_condition,
)
from src.stats.conditions import wilder_rsi
from tests.stats.factories import frame_from_closes, quarterly_pe, random_frame

ALL_CONDITIONS = [
    PriceVsMA(window=50, side="above"),
    PriceVsMA(window=20, side="below"),
    ReturnOver(lookback=20, op="lte", threshold=-0.1),
    DrawdownFromHigh(window=250, op="lte", threshold=-0.2),
    VolumeRatio(window=20, op="gte", threshold=1.5),
    RsiBand(window=14, low=0, high=30),
    ValuationPercentile(field="pe", lookback=12, min_history=4, op="lte", threshold=0.3),
    MarketRegime(regime="above_ma", window=100),
    And(conditions=[PriceVsMA(window=20, side="above"), Not(condition=RsiBand(low=70, high=100))]),
    Or(
        conditions=[
            ReturnOver(lookback=5, op="gte", threshold=0.05),
            VolumeRatio(op="gte", threshold=2),
        ]
    ),
]


def _ctx(seed: int = 0) -> EvalContext:
    return EvalContext(
        fundamentals=quarterly_pe(seed=seed),
        market=random_frame(900, seed=seed + 100, ticker="VNINDEX", start="2017-10-02"),
    )


# --- JSON contract -----------------------------------------------------------------------------


@pytest.mark.parametrize("condition", ALL_CONDITIONS, ids=lambda c: c.type)
def test_json_round_trip(condition):
    text = condition_to_json(condition)
    assert parse_condition(text) == condition
    assert parse_condition(json.loads(text)) == condition


def test_nested_payload_parses_to_models():
    payload = {
        "type": "and",
        "conditions": [
            {"type": "price_vs_ma", "window": 200, "side": "above"},
            {"type": "not", "condition": {"type": "rsi_band", "low": 70, "high": 100}},
        ],
    }
    parsed = parse_condition(payload)
    assert isinstance(parsed, And)
    assert isinstance(parsed.conditions[1], Not)


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "eval", "expr": "close > 5"},
        "close > ma(50)",
        {"type": "price_vs_ma", "window": "50; import os", "side": "above"},
        {"type": "price_vs_ma", "window": 1, "side": "above"},
        {"type": "price_vs_ma", "window": 50, "side": "sideways"},
        {"type": "price_vs_ma", "window": 50, "side": "above", "extra": 1},
        {"type": "rsi_band", "low": 80, "high": 20},
        {"type": "and", "conditions": []},
        {"type": "not"},
        {"window": 50, "side": "above"},
    ],
)
def test_invalid_payload_rejected(payload):
    with pytest.raises(ValidationError):
        parse_condition(payload if isinstance(payload, dict) else json.dumps(payload))


def test_conditions_are_immutable():
    c = PriceVsMA(window=50, side="above")
    with pytest.raises(ValidationError):
        c.window = 10  # type: ignore[misc]


# --- values ------------------------------------------------------------------------------------


def test_price_vs_ma_matches_manual_rolling_mean():
    frame = frame_from_closes([10, 11, 12, 11, 15, 9])
    got = PriceVsMA(window=3, side="above").evaluate(frame, EvalContext()).tolist()
    # MA3: -, -, 11, 11.33, 12.67, 11.67
    assert got == [False, False, True, False, True, False]
    below = PriceVsMA(window=3, side="below").evaluate(frame, EvalContext()).tolist()
    assert below == [False, False, False, True, False, True]


def test_volume_ratio_compares_with_previous_days_only():
    frame = frame_from_closes([1, 1, 1, 1], volumes=[100, 100, 100, 300])
    got = VolumeRatio(window=3, op="gte", threshold=3).evaluate(frame, EvalContext())
    assert got.tolist() == [False, False, False, True]


def test_drawdown_and_return_over():
    frame = frame_from_closes([100, 120, 90, 96])
    dd = DrawdownFromHigh(window=2, op="lte", threshold=-0.2).evaluate(frame, EvalContext())
    assert dd.tolist() == [False, False, True, False]
    ret = ReturnOver(lookback=1, op="lte", threshold=-0.2).evaluate(frame, EvalContext())
    assert ret.tolist() == [False, False, True, False]


def test_rsi_bounds_and_warmup():
    frame = random_frame(300, seed=2)
    rsi = wilder_rsi(frame.close, 14)
    assert rsi.iloc[:14].isna().all()
    assert ((rsi.dropna() >= 0) & (rsi.dropna() <= 100)).all()


def test_not_keeps_warmup_days_false():
    frame = frame_from_closes([10, 11, 12, 11, 15, 9])
    got = Not(condition=PriceVsMA(window=3, side="above")).evaluate(frame, EvalContext())
    assert got.tolist() == [False, False, False, True, False, True]


def test_conditions_needing_context_raise_without_it():
    frame = random_frame(100)
    with pytest.raises(ConditionError):
        ValuationPercentile(op="lte", threshold=0.2).evaluate(frame, EvalContext())
    with pytest.raises(ConditionError):
        MarketRegime(regime="above_ma").evaluate(frame, EvalContext())


def test_market_regime_uses_index_state_known_on_the_day():
    idx = pd.bdate_range("2024-01-01", periods=6, name="date")
    market = frame_from_closes([10, 10, 10, 20, 20, 20], index=idx, ticker="VNINDEX")
    # Ticker trades on days 0, 2, 4, 5 only; MA2 of the index is defined from day 1.
    frame = frame_from_closes([1, 1, 1, 1], index=idx[[0, 2, 4, 5]])
    got = MarketRegime(regime="above_ma", window=2).evaluate(frame, EvalContext(market=market))
    # index above MA2 on day 3 only (20 > 15); day 4 sees its own state (20 == 20 -> False).
    assert got.tolist() == [False, False, False, False]
    frame2 = frame_from_closes([1, 1], index=idx[[3, 4]])
    got2 = MarketRegime(regime="above_ma", window=2).evaluate(frame2, EvalContext(market=market))
    assert got2.tolist() == [True, False]


# --- look-ahead --------------------------------------------------------------------------------


@pytest.mark.parametrize("condition", ALL_CONDITIONS, ids=lambda c: c.type)
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_values_up_to_t_do_not_depend_on_later_data(condition, seed):
    """Property: for random cut points t, evaluate(full)[:t] == evaluate(data <= t)."""
    frame = random_frame(800, seed=seed)
    ctx = _ctx(seed)
    full = condition.evaluate(frame, ctx)
    assert full.any() and not full.all()  # the property is not vacuous
    rng = np.random.default_rng(seed)
    for pos in rng.integers(1, len(frame) - 1, size=12):
        cut = frame.data.index[pos].date()
        truncated_ctx = EvalContext(
            fundamentals=ctx.fundamentals,  # PIT filtering is itself tested in test_pit.py
            market=ctx.market.until(cut) if ctx.market is not None else None,
        )
        part = condition.evaluate(frame.until(cut), truncated_ctx)
        pd.testing.assert_series_equal(part, full.iloc[: pos + 1], check_names=False)


def test_fundamentals_published_after_t_do_not_change_condition_at_t():
    frame = random_frame(800, seed=5)
    pit = quarterly_pe(seed=5)
    cond = ValuationPercentile(field="pe", lookback=12, min_history=4, op="lte", threshold=0.4)
    full = cond.evaluate(frame, EvalContext(fundamentals=pit))
    snaps = pit.snapshots
    for k in (6, 10, 15):
        cutoff = pd.Timestamp(snaps[k].published_on)
        visible = type(pit)(snaps[:k])  # only what was published before snapshot k
        part = cond.evaluate(frame, EvalContext(fundamentals=visible))
        mask = frame.data.index < cutoff
        pd.testing.assert_series_equal(part[mask], full[mask])
