"""Characterization: VN30F maths (P&L, ký quỹ, đáo hạn, hedge, basis) and the paper-trading sim."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from src.market import deriv_sim as sim
from src.market import derivatives as dv
from tests.characterization.data import make_bars
from tests.characterization.golden import assert_golden


def test_contract_calendar():
    out = {
        "expiry": {
            f"{y}-{m}": dv.expiry_date(y, m) for y in (2025, 2026, 2027) for m in range(1, 13)
        },
        "active": {
            d.isoformat(): dv.active_contracts(d)
            for d in (
                date(2026, 11, 15),
                date(2026, 11, 19),
                date(2026, 11, 20),
                date(2026, 12, 31),
            )
        },
        "codes": [dv.contract_code(2026, m) for m in (1, 6, 12)]
        + [dv.krx_code(2026, m) for m in (1, 6, 12)],
        "expiry_for_code": {
            c: dv.expiry_for_code(c) for c in ("VN30F2612", "VN30F2701", "41I1G6000", "BAD")
        },
    }
    assert_golden("deriv_calendar", out)


def test_pnl_margin_position():
    out = {
        "pnl": [
            dv.pnl(s, q, e, p)
            for s in ("long", "short", "LONG")
            for q, e, p in ((1, 1350.5, 1362.3), (3, 1400.0, 1388.1))
        ],
        "margin": [dv.initial_margin(p, q) for p, q in ((1350.5, 1), (1388.1, 4))],
        "margin_rate": dv.initial_margin(1350.5, 2, im_rate=0.2),
        "round_tick": [dv.round_tick(p) for p in (1350.04, 1350.05, 1350.06, 1349.95)],
        "view": dv.position_view("VN30F2612", "long", 2, 1340.2, 1352.7, date(2026, 11, 15)),
        "view_short": dv.position_view("VN30F2701", "short", 1, 1360.0, 1352.7, date(2026, 11, 15)),
    }
    assert_golden("deriv_pnl_margin", out)


def test_beta_hedge_basis():
    idx = [b.close for b in make_bars(1, n=260, start_price=1300.0)]
    a = [b.close for b in make_bars(11, n=260)]
    ir, ar = dv.daily_returns(idx), dv.daily_returns(a)
    beta = dv.beta(ar, ir)
    plan = dv.hedge_plan(
        [("FPT", 124_600_000.0, beta), ("VCB", 44_550_000.0, 0.82), ("MWG", 52_320_000.0, None)],
        1349.8,
        "VN30F2612",
        hedge_ratio=0.75,
        index_level=1352.1,
    )
    days = [date(2026, 1, 5) + timedelta(days=i) for i in range(200)]
    fut = {d: 1300 + i * 0.37 - (i % 13) * 0.9 for i, d in enumerate(days) if d.weekday() < 5}
    spot = {d: 1302 + i * 0.36 for i, d in enumerate(days) if d.weekday() < 5}
    expiries = [dv.expiry_date(2026, m) for m in range(1, 9)]
    out = {
        "beta": beta,
        "beta_short": dv.beta([0.01], [0.02]),
        "hedge": plan,
        "basis": dv.basis_stats(fut, spot, expiries, current=-2.3),
    }
    assert_golden("deriv_hedge_basis", out)


def _contracts(price: float, dte: int):
    return [
        {"series": "F1M", "code": "VN30F2611", "price": price, "days_to_expiry": dte},
        {"series": "F2M", "code": "VN30F2612", "price": price + 1.5, "days_to_expiry": dte + 30},
        {"series": "F1Q", "code": "VN30F2703", "price": price + 3.0, "days_to_expiry": dte + 120},
        {"series": "F2Q", "code": "VN30F2706", "price": price + 4.0, "days_to_expiry": dte + 210},
    ]


SCENARIOS = [
    ("flat_buy", None, "NGHIENG_MUA", 1350.0, 10, {}),
    ("flat_avoid", None, "NGHIENG_TRANH", 1350.0, 10, {}),
    ("flat_neutral", None, "TRUNG_TINH", 1350.0, 10, {}),
    ("flat_buy_fade", None, "NGHIENG_MUA", 1350.0, 10, {"fade": True}),
    ("flat_buy_crowd", None, "NGHIENG_MUA", 1350.0, 10, {"atr": 12.0, "move": 15.0}),
    (
        "long_stop",
        sim.SimPosition("VN30F2611", sim.LONG, 1, 1360.0, 1345.0, 1390.0),
        "NGHIENG_MUA",
        1344.0,
        10,
        {},
    ),
    (
        "long_target",
        sim.SimPosition("VN30F2611", sim.LONG, 1, 1320.0, 1305.0, 1350.0),
        "NGHIENG_MUA",
        1351.0,
        10,
        {},
    ),
    (
        "long_signal_flip",
        sim.SimPosition("VN30F2611", sim.LONG, 1, 1345.0, 1330.0, 1375.0),
        "NGHIENG_TRANH",
        1350.0,
        10,
        {},
    ),
    (
        "long_neutral_small_edge_closes",
        sim.SimPosition("VN30F2611", sim.LONG, 1, 1345.0, 1330.0, 1375.0),
        "TRUNG_TINH",
        1350.0,
        10,
        {"edge": 0.03},
    ),
    (
        "long_neutral_large_edge_held",
        sim.SimPosition("VN30F2611", sim.LONG, 1, 1345.0, 1330.0, 1375.0),
        "TRUNG_TINH",
        1350.0,
        10,
        {"edge": 0.08},
    ),
    (
        "long_roll",
        sim.SimPosition("VN30F2611", sim.LONG, 1, 1345.0, 1330.0, 1375.0),
        "NGHIENG_MUA",
        1350.0,
        1,
        {},
    ),
    ("reentry_blocked", None, "NGHIENG_MUA", 1350.0, 10, {"reentry_blocked": True}),
]


@pytest.mark.parametrize(
    ("name", "pos", "sug", "price", "dte", "kw"), SCENARIOS, ids=[s[0] for s in SCENARIOS]
)
def test_sim_step(name, pos, sug, price, dte, kw):
    kw = dict(kw)
    blocked = kw.pop("reentry_blocked", False)
    for pname, params in (
        ("default", sim.SimParams()),
        ("atr", sim.SimParams(stop_atr=1.2, target_atr=2.0)),
    ):
        res = sim.step(
            pos,
            sug,
            _contracts(price, dte),
            params,
            blocked,
            atr=kw.get("atr", 10.0),
            **{k: v for k, v in kw.items() if k != "atr"},
        )
        assert_golden(f"deriv_sim_step_{name}_{pname}", res)


def test_sim_helpers():
    p = sim.SimParams()
    trades = [
        {"side": sim.LONG, "pnl": 1_200_000.0, "reason": "target"},
        {"side": sim.SHORT, "pnl": -650_000.0, "reason": "stop"},
        {"side": sim.LONG, "pnl": -150_000.0, "reason": "signal"},
        {"side": sim.SHORT, "pnl": 2_100_000.0, "reason": "roll"},
    ]
    out = {
        "signal_side": [
            sim.signal_side(s) for s in ("NGHIENG_MUA", "NGHIENG_TRANH", "TRUNG_TINH", None)
        ],
        "points": [sim.points(sim.LONG, 1350, 1362.4), sim.points(sim.SHORT, 1350, 1362.4)],
        "trade_pnl": sim.trade_pnl(sim.LONG, 2, 1350.0, 1361.3, sim.DEFAULT_FEE_PER_SIDE),
        "levels": [
            sim.levels(s, e, p) for s in (sim.LONG, sim.SHORT) for e in (1349.6, 1355.0, 1350.2)
        ],
        "levels_atr": sim.levels(
            sim.LONG, 1350.0, sim.SimParams(stop_atr=1.5, target_atr=2.5), atr=11.3
        ),
        "atr": sim.atr(make_bars(3, n=40)[-20:]),
        "stats": sim.stats(trades),
        "stats_empty": sim.stats([]),
        "primary": [
            sim.choose_primary(m, {"pnl": 10}, {"pnl": 20})
            for m in ("base", "fade", "auto", "best")
        ],
    }
    assert_golden("deriv_sim_helpers", out)
