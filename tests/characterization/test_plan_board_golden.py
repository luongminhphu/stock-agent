"""Characterization: plan lights (xanh/vàng/đỏ), level suggestions, board rows/summary."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from src.market.baserate import analyze
from src.readmodel.position_board import build_rows, summarize
from src.thesis.plan import BeliefInput, evaluate_plan, suggest_levels
from tests.characterization.data import make_bars
from tests.characterization.golden import assert_golden

TODAY = date(2026, 11, 14)
STATE = {"trend": "above_both", "range_52w": "high", "earnings": "strong", "valuation": "expensive"}
BELIEFS = [
    BeliefInput("EPS tăng mạnh", check_key="loi_nhuan_tang"),
    BeliefInput("Giá trên MA50/MA200", check_key="xu_huong_len"),
    BeliefInput("Tự ghi — đúng", manual_status="valid"),
    BeliefInput("Tự ghi — sai", manual_status="invalid"),
    BeliefInput("Giá rẻ", check_key="gia_re"),
    BeliefInput("Không rõ khoá", check_key="unknown_key"),
]


def test_evaluate_plan_matrix():
    cases = {
        "baseline_review_soon": dict(price=124_600, beliefs=BELIEFS[:2]),
        "near_stop": dict(price=110_000, beliefs=BELIEFS[:2]),
        "hit_stop": dict(price=107_500, beliefs=BELIEFS[:2]),
        "hit_target": dict(price=139_000, beliefs=BELIEFS[:2]),
        "beliefs_mixed": dict(price=124_600, beliefs=BELIEFS),
        "overdue": dict(price=124_600, beliefs=BELIEFS[:2], review_by=date(2026, 11, 1)),
        "no_price": dict(price=None, beliefs=BELIEFS[:2]),
        "closed": dict(price=124_600, beliefs=BELIEFS[:2], closed=True),
        "bad_state": dict(
            price=124_600,
            beliefs=BELIEFS[:2],
            state={"trend": "below_both", "earnings": "declining"},
        ),
    }
    out = {}
    for name, kw in cases.items():
        args = dict(
            closed=False,
            entry_price=118_000.0,
            stop_price=108_000.0,
            target_price=138_000.0,
            review_by=date(2026, 11, 20),
            today=TODAY,
            state=STATE,
        )
        args.update(kw)
        out[name] = evaluate_plan(**args)
    assert_golden("plan_evaluate", out)


def test_suggest_levels():
    out = [
        suggest_levels(
            118_000.0, TODAY, typical_drawdown=-0.09, median_return=0.078, p90_return=0.24
        ),
        suggest_levels(
            25_150.0, TODAY, typical_drawdown=-0.07, median_return=-0.023, p90_return=0.15
        ),
        suggest_levels(61_800.0, TODAY),
    ]
    assert_golden("plan_suggest_levels", out)


def test_board_rows_and_summary():
    reports = {
        t: analyze(t, make_bars(seed))
        for t, seed in (("FPT", 11), ("VCB", 23), ("HPG", 47), ("VNM", 5))
    }
    reports["MWG"] = analyze("MWG", make_bars(9, n=300))  # insufficient history
    positions = [
        SimpleNamespace(ticker="FPT", qty=1000.0, avg_cost=118_295.0),
        SimpleNamespace(ticker="vcb", qty=500.0, avg_cost=92_230.0),
        SimpleNamespace(ticker="HPG", qty=2000.0, avg_cost=27_568.75),
        SimpleNamespace(ticker="MWG", qty=800.0, avg_cost=61_152.5),
    ]
    prices = {"FPT": 124_600.0, "VCB": 89_100.0, "HPG": 25_150.0, "VNM": 61_800.0}
    rows = build_rows(positions, ["VNM", "SSI", "fpt"], prices, reports, {"SSI": "403 Forbidden"})
    assert_golden("board_rows", {"rows": rows, "summary": summarize(rows)})
