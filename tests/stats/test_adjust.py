"""Corporate-action adjustment against hand-computed answers, and the VCI cross-check."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from src.stats import CorporateAction, CorporateActionKind, adjust_prices, cross_check
from tests.stats.factories import frame_from_closes

K = CorporateActionKind
# Sessions: 2024-06-03 (Mon) .. 2024-06-06 (Thu); ex-date is the third session.
EX = date(2024, 6, 5)


def _raw(closes: list[float], volumes: list[float] | None = None):
    return frame_from_closes(closes, start="2024-06-03", volumes=volumes, adjusted=False)


@pytest.mark.parametrize(
    ("action", "closes", "expected_before", "ref_price"),
    [
        # Cash 2,000 on P = 50,000: ref = 48,000, f = 0.96.
        (
            CorporateAction(ex_date=EX, kind=K.CASH_DIVIDEND, cash_per_share=2000),
            [50000, 50000, 48500, 49000],
            48000.0,
            48000.0,
        ),
        # 20% stock dividend on P = 36,000: ref = 36,000 / 1.2 = 30,000.
        (
            CorporateAction(ex_date=EX, kind=K.STOCK_DIVIDEND, ratio=0.2),
            [36000, 36000, 30000, 30300],
            30000.0,
            30000.0,
        ),
        # 1:2 split on P = 100,000: ref = 50,000.
        (
            CorporateAction(ex_date=EX, kind=K.SPLIT, ratio=2.0),
            [100000, 100000, 50000, 51000],
            50000.0,
            50000.0,
        ),
        # Rights 2:1 (ratio 0.5) at 10,000 on P = 40,000: (40,000 + 5,000) / 1.5 = 30,000.
        (
            CorporateAction(ex_date=EX, kind=K.RIGHTS_ISSUE, ratio=0.5, subscription_price=10000),
            [40000, 40000, 30000, 30600],
            30000.0,
            30000.0,
        ),
    ],
    ids=["cash", "stock20", "split1to2", "rights"],
)
def test_single_action_matches_hand_result(action, closes, expected_before, ref_price):
    result = adjust_prices(_raw(closes), [action])
    adj = result.frame.close.to_numpy()
    assert adj[0] == pytest.approx(expected_before, rel=1e-12)
    assert adj[1] == pytest.approx(expected_before, rel=1e-12)
    # On and after the ex-date prices stay as traded.
    assert adj[2:] == pytest.approx(closes[2:], rel=1e-12)
    # Continuity: the adjusted last close before the ex-date equals the reference price, so the
    # return across the ex-date is the market move only.
    assert adj[1] == pytest.approx(ref_price, rel=1e-12)
    assert adj[2] / adj[1] - 1 == pytest.approx(closes[2] / ref_price - 1, rel=1e-12)
    assert result.frame.adjusted is True
    assert result.warnings == []


def test_stock_dividend_scales_volume_before_ex_date():
    action = CorporateAction(ex_date=EX, kind=K.STOCK_DIVIDEND, ratio=0.2)
    result = adjust_prices(_raw([36000, 36000, 30000, 30300], [1000, 1000, 1000, 1000]), [action])
    assert result.frame.volume.tolist() == pytest.approx([1200, 1200, 1000, 1000])


def test_cash_dividend_leaves_volume_unchanged():
    action = CorporateAction(ex_date=EX, kind=K.CASH_DIVIDEND, cash_per_share=2000)
    result = adjust_prices(_raw([50000, 50000, 48500, 49000], [10, 20, 30, 40]), [action])
    assert result.frame.volume.tolist() == [10, 20, 30, 40]


def test_combined_actions_on_one_ex_date_use_exchange_formula():
    # Cash 1,000 + 10% bonus on P = 23,000: ref = (23,000 - 1,000) / 1.1 = 20,000.
    actions = [
        CorporateAction(ex_date=EX, kind=K.CASH_DIVIDEND, cash_per_share=1000),
        CorporateAction(ex_date=EX, kind=K.BONUS_SHARES, ratio=0.1),
    ]
    result = adjust_prices(_raw([23000, 23000, 20000, 20100]), actions)
    assert result.frame.close.iloc[1] == pytest.approx(20000.0, rel=1e-12)


def test_factors_compound_backwards_across_ex_dates():
    # Split 1:2 on 2024-06-04 (P = 100,000), then cash 2,000 on 2024-06-06 (P = 50,000).
    raw = frame_from_closes([100000, 50000, 50000, 48000], start="2024-06-03", adjusted=False)
    actions = [
        CorporateAction(ex_date=date(2024, 6, 4), kind=K.SPLIT, ratio=2.0),
        CorporateAction(ex_date=date(2024, 6, 6), kind=K.CASH_DIVIDEND, cash_per_share=2000),
    ]
    result = adjust_prices(raw, actions)
    f_cash = 48000 / 50000
    assert result.factors.tolist() == pytest.approx([0.5 * f_cash, f_cash, f_cash, 1.0])
    assert result.frame.close.tolist() == pytest.approx([48000, 48000, 48000, 48000])


def test_action_before_first_bar_is_ignored():
    raw = _raw([10000, 10100, 10200, 10300])
    action = CorporateAction(ex_date=date(2024, 1, 2), kind=K.SPLIT, ratio=2.0)
    assert adjust_prices(raw, [action]).frame.close.tolist() == [10000, 10100, 10200, 10300]


def test_rights_without_price_is_skipped_with_warning():
    action = CorporateAction(ex_date=EX, kind=K.RIGHTS_ISSUE, ratio=0.2)
    result = adjust_prices(_raw([40000, 40000, 36000, 36000]), [action])
    assert result.frame.close.tolist() == [40000, 40000, 36000, 36000]
    assert [w.code for w in result.warnings] == ["rights_price_unknown"]


def test_adjust_refuses_already_adjusted_frame():
    with pytest.raises(ValueError):
        adjust_prices(frame_from_closes([1, 2, 3], adjusted=True), [])


@pytest.mark.parametrize(
    "payload",
    [
        {"ex_date": "2024-06-05", "kind": "cash_dividend"},
        {"ex_date": "2024-06-05", "kind": "stock_dividend"},
        {"ex_date": "2024-06-05", "kind": "split", "ratio": 0},
        {"ex_date": "2024-06-05", "kind": "merger", "ratio": 1},
        {"ex_date": "2024-06-05", "kind": "split", "ratio": 2, "note": "x"},
    ],
)
def test_invalid_corporate_action_rejected(payload):
    with pytest.raises(ValidationError):
        CorporateAction.model_validate(payload)


# --- cross_check -----------------------------------------------------------------------------


def _market_path(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return 30000 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))


def _raw_with_events(seed: int = 3):
    """Raw (as-traded) series with a 20% stock dividend and a cash dividend applied."""
    idx = pd.bdate_range("2023-01-02", periods=120, name="date")
    path = _market_path(len(idx), seed)
    stock_ex, cash_ex = idx[40], idx[90]
    raw = path.copy()
    raw[idx >= stock_ex] /= 1.2  # shares x1.2 from the ex-date on
    cash = 1500.0
    raw[idx >= cash_ex] -= cash
    actions = [
        CorporateAction(ex_date=stock_ex.date(), kind=K.STOCK_DIVIDEND, ratio=0.2),
        CorporateAction(ex_date=cash_ex.date(), kind=K.CASH_DIVIDEND, cash_per_share=cash),
    ]
    frame = frame_from_closes(raw, index=idx, adjusted=False)
    return frame, actions


def test_cross_check_passes_correctly_adjusted_series():
    raw, actions = _raw_with_events()
    good = adjust_prices(raw, actions).frame
    assert cross_check(good, actions) == []


def test_cross_check_flags_unadjusted_series():
    raw, actions = _raw_with_events()
    wrong = raw.with_data(raw.data, adjusted=True)  # vendor claims adjusted but is not
    warnings = cross_check(wrong, actions)
    assert [w.code for w in warnings] == ["unadjusted_jump", "unadjusted_jump"]
    stock = warnings[0]
    assert stock.ex_date == actions[0].ex_date
    assert stock.expected_jump == pytest.approx(1 / 1.2 - 1, abs=1e-9)
    assert "GDKHQ" in stock.message


def test_cross_check_flags_double_adjustment():
    raw, actions = _raw_with_events()
    once = adjust_prices(raw, actions[:1]).frame
    twice = adjust_prices(once.with_data(once.data, adjusted=False), actions[:1]).frame
    assert [w.code for w in cross_check(twice, actions[:1])] == ["double_adjusted_jump"]


def test_cross_check_skips_events_below_min_jump_and_outside_data():
    raw, _ = _raw_with_events()
    tiny = CorporateAction(
        ex_date=raw.data.index[60].date(), kind=K.CASH_DIVIDEND, cash_per_share=50
    )
    outside = CorporateAction(ex_date=date(2030, 1, 2), kind=K.SPLIT, ratio=2.0)
    unadjusted = raw.with_data(raw.data, adjusted=True)
    assert cross_check(unadjusted, [tiny, outside]) == []


def test_cross_check_reports_ex_date_without_session():
    raw, _ = _raw_with_events()
    saturday = date(2023, 2, 4)
    action = CorporateAction(ex_date=saturday, kind=K.SPLIT, ratio=2.0)
    assert [w.code for w in cross_check(raw, [action])] == ["ex_date_not_in_data"]


def test_cross_check_does_not_guess_when_rights_price_unknown():
    raw, _ = _raw_with_events()
    ex = raw.data.index[60].date()
    actions = [
        CorporateAction(ex_date=ex, kind=K.BONUS_SHARES, ratio=0.2),
        CorporateAction(ex_date=ex, kind=K.RIGHTS_ISSUE, ratio=0.5),
    ]
    unadjusted = raw.with_data(raw.data, adjusted=True)
    assert [w.code for w in cross_check(unadjusted, actions)] == ["rights_price_unknown"]
