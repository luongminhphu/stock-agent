"""Characterization: market.indicators, price_rules, RRG core."""

from __future__ import annotations

from src.market import indicators as ind
from src.market.price_rules import is_on_tick, snap_to_tick, tick_size
from src.market.rrg_service import _compute_rrg, _quadrant
from tests.characterization.data import make_bars
from tests.characterization.golden import assert_golden

BARS = make_bars(31, n=400)
CLOSES = [b.close for b in BARS]
HIGHS = [b.high for b in BARS]
LOWS = [b.low for b in BARS]
VOLS = [float(b.volume) for b in BARS]


def test_indicators():
    out = {
        "sma": {p: ind.sma(CLOSES, p) for p in (5, 20, 50, 200)},
        "ema_first": ind.ema(CLOSES[-60:], 12),
        "ema_sma": ind.ema(CLOSES[-60:], 12, seed="sma"),
        "rsi": {p: ind.rsi(CLOSES, p) for p in (7, 14, 21)},
        "macd_hist": ind.macd_histogram(CLOSES),
        "atr": {p: ind.atr(HIGHS, LOWS, CLOSES, p) for p in (5, 14)},
        "volume_ratio": ind.volume_ratio(VOLS),
        "high_low": {lb: ind.high_low(CLOSES, lb) for lb in (20, 60, 252)},
        "edge_short": {"rsi": ind.rsi(CLOSES[:5]), "sma": ind.sma(CLOSES[:3], 5)},
    }
    assert_golden("indicators", out)


def test_price_rules():
    prices = [9_990, 10_000, 10_049, 10_050, 49_975, 50_020, 51_380, 99_960, 123_456, 7_777]
    out = {
        ex: [
            {"p": p, "tick": tick_size(p, ex), "snap": snap_to_tick(p, ex), "on": is_on_tick(p, ex)}
            for p in prices
        ]
        for ex in ("HOSE", "HNX", "UPCOM", "hose", None)
    }
    assert_golden("price_rules", out)


def test_rrg_core():
    bench = [b.close for b in make_bars(1, n=300, start_price=600.0)]
    out = {}
    for seed in (11, 23, 47):
        closes = [b.close for b in make_bars(seed, n=300)]
        out[str(seed)] = _compute_rrg(closes, bench, 8)
    out["quadrants"] = [
        _quadrant(r, m) for r, m in ((101, 101), (101, 99), (99, 99), (99, 101), (100, 100))
    ]
    assert_golden("rrg_core", out)
