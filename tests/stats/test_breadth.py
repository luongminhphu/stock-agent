"""Breadth over a basket: hand-built tickers with known states on the last day."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.stats.breadth import analyze_breadth, breadth_table
from tests.stats.factories import (
    assert_plain_summary,
    frame_from_closes,
    perturb_after,
    random_frame,
)

IDX = pd.bdate_range("2020-01-01", periods=300, name="date")


def _basket():
    up = frame_from_closes(np.linspace(100, 200, 300), ticker="UP", index=IDX)
    down = frame_from_closes(np.linspace(200, 100, 300), ticker="DOWN", index=IDX)
    young = frame_from_closes(np.linspace(100, 120, 100), ticker="NEW", index=IDX[-100:])
    return {"UP": up, "DOWN": down, "NEW": young}


def test_last_day_counts_by_hand():
    rep = analyze_breadth(_basket(), universe="mẫu")
    t = rep.today
    assert t.n_tickers == 3
    assert (t.above_ma50, t.n_ma50) == (2, 3)  # UP and NEW above MA50, DOWN below
    assert (t.above_ma200, t.n_ma200) == (1, 2)  # NEW has no MA200 yet
    assert (t.advances, t.declines) == (2, 1)
    assert (t.new_highs, t.new_lows) == (1, 1)  # NEW has no 250-session window
    assert t.pct_above_ma50 == pytest.approx(2 / 3)
    assert rep.survivorship_bias and rep.warnings()
    assert_plain_summary(rep.plain_summary())


def test_percentile_vs_history_by_hand():
    frames = _basket()
    table = breadth_table(frames)
    share = (table["above_ma50"] / table["n_ma50"]).dropna()
    rep = analyze_breadth(frames)
    assert rep.percentiles["pct_above_ma50"] == pytest.approx(np.mean(share <= share.iloc[-1]))
    assert rep.n_days == 300


def test_no_look_ahead():
    frames = {f"T{i}": random_frame(600, seed=i, ticker=f"T{i}") for i in range(6)}
    t = frames["T0"].data.index[400].date()
    perturbed = {k: perturb_after(f, t, seed=i) for i, (k, f) in enumerate(frames.items())}
    assert analyze_breadth(frames, as_of=t) == analyze_breadth(perturbed, as_of=t)
    assert analyze_breadth(frames, as_of=t).today.day == t


def test_short_history_and_empty():
    rep = analyze_breadth(
        {"A": frame_from_closes([10, 11, 12]), "B": frame_from_closes([10, 9, 8])}
    )
    assert rep.today.pct_above_ma50 is None
    assert_plain_summary(rep.plain_summary())
    assert any("kém tin cậy" in w for w in rep.warnings())
    with pytest.raises(ValueError):
        analyze_breadth({})
