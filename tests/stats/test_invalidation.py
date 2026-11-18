"""Quantitative invalidation rules: construction rejects free text; evaluation is point in time."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from src.stats import (
    And,
    DrawdownFromHigh,
    EvalContext,
    MarketRegime,
    Not,
    PriceVsMA,
    ReturnOver,
    RsiBand,
    VolumeRatio,
)
from src.stats.invalidation import InvalidationRule, evaluate
from tests.stats.factories import (
    assert_plain_summary,
    frame_from_closes,
    perturb_after,
    random_frame,
)


@pytest.mark.parametrize(
    "payload",
    [
        {"label": "Câu chuyện thay đổi", "condition": {"type": "text", "text": "ban lãnh đạo đổi"}},
        {"label": "Không có điều kiện"},
        {
            "label": "Thừa trường",
            "condition": {"type": "price_vs_ma", "window": 50, "side": "below"},
            "note": "khi thị trường xấu",
        },
        {
            "label": "Ngưỡng chữ",
            "condition": {
                "type": "return_over",
                "lookback": 20,
                "op": "lte",
                "threshold": "giảm nhiều",
            },
        },
        {
            "label": "Giá sẽ giảm",
            "condition": {"type": "price_vs_ma", "window": 50, "side": "below"},
        },
        {"label": "", "condition": {"type": "price_vs_ma", "window": 50, "side": "below"}},
    ],
)
def test_non_quantitative_rules_are_rejected(payload):
    with pytest.raises(ValidationError):
        InvalidationRule.model_validate(payload)


def test_json_round_trip():
    rule = InvalidationRule(label="Gãy MA200", condition=PriceVsMA(window=200, side="below"))
    assert InvalidationRule.model_validate_json(rule.model_dump_json()) == rule


def test_drawdown_rule_by_hand():
    # 5-session high from idx 4 on: 121, 121, 130, 130, 130 -> drawdown 0, −0,8%, 0, −10%,
    # −23,1% (idx 8 = 13/01/2020); only the last day is <= −20%.
    frame = frame_from_closes([100, 110, 99, 88, 121, 120, 130, 117, 100])
    rule = InvalidationRule(
        label="Giảm 20% từ đỉnh", condition=DrawdownFromHigh(window=5, op="lte", threshold=-0.2)
    )
    st = evaluate(rule, frame)
    assert st.triggered and st.defined
    assert st.reading.value == pytest.approx(100 / 130 - 1)
    assert st.reading.threshold == -0.2
    assert st.last_true == date(2020, 1, 13)
    assert_plain_summary(st.plain_summary())
    before = evaluate(rule, frame, as_of=date(2020, 1, 12))  # Sunday -> last session 10/01
    assert not before.triggered and before.as_of == date(2020, 1, 10)
    assert before.last_true is None  # the −20% on idx 3 falls in the 5-session warm-up
    assert_plain_summary(before.plain_summary())


def test_triggered_matches_condition_evaluate_and_last_true():
    frame = random_frame(800, seed=21)
    cond = And(
        conditions=[
            PriceVsMA(window=50, side="below"),
            ReturnOver(lookback=20, op="lte", threshold=-0.05),
        ]
    )
    rule = InvalidationRule(label="Gãy xu hướng", condition=cond)
    held = cond.evaluate(frame, EvalContext())
    for pos in (300, 500, 799):
        t = frame.data.index[pos].date()
        st = evaluate(rule, frame, as_of=t)
        assert st.triggered == bool(held.iloc[pos])
        past = held.iloc[: pos + 1]
        expected = past[past].index[-1].date() if past.any() else None
        assert st.last_true == expected
        assert len(st.reading.parts) == 2
        assert_plain_summary(st.plain_summary())


@pytest.mark.parametrize(
    "condition",
    [
        PriceVsMA(window=50, side="below"),
        VolumeRatio(window=20, op="gte", threshold=2.0),
        RsiBand(window=14, low=0, high=30),
        Not(condition=ReturnOver(lookback=60, op="gte", threshold=0.0)),
        MarketRegime(regime="below_ma", window=100),
    ],
)
def test_no_look_ahead(condition):
    frame = random_frame(700, seed=22)
    market = random_frame(700, seed=23, ticker="VNINDEX")
    t = frame.data.index[450].date()
    rule = InvalidationRule(label="Điều kiện", condition=condition)
    a = evaluate(rule, frame, EvalContext(market=market), as_of=t)
    b = evaluate(
        rule, perturb_after(frame, t), EvalContext(market=perturb_after(market, t)), as_of=t
    )
    assert a == b
    assert_plain_summary(a.plain_summary())
    assert a.detail_lines()


def test_undefined_and_empty():
    rule = InvalidationRule(label="Gãy MA200", condition=PriceVsMA(window=200, side="below"))
    st = evaluate(rule, random_frame(50))
    assert not st.defined and not st.triggered
    assert_plain_summary(st.plain_summary())
    with pytest.raises(ValueError):
        evaluate(rule, random_frame(50), as_of=date(2000, 1, 1))
