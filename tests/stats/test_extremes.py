"""Extremes for the briefing: only latest values at or beyond P5/P95 of their own history."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from src.stats.extremes import find_extremes
from tests.stats.factories import assert_plain_summary

IDX = pd.bdate_range("2020-01-01", periods=100, name="date")


def test_only_extremes_are_reported():
    series = {
        "Rising": pd.Series(np.arange(100.0), index=IDX),  # latest = max -> high
        "Falling": pd.Series(-np.arange(100.0), index=IDX),  # latest = min -> low
        "Middle": pd.Series(np.r_[np.arange(99.0), 50.0], index=IDX),
        "Short": pd.Series(np.arange(10.0), index=IDX[:10]),  # < 30 values
    }
    rep = find_extremes(series, percent={"Falling"})
    names = {i.name: i for i in rep.items}
    assert set(names) == {"Rising", "Falling"}
    assert names["Rising"].side == "high" and names["Rising"].percentile == 1.0
    assert names["Falling"].side == "low" and names["Falling"].percentile == pytest.approx(0.01)
    assert names["Rising"].p_high == pytest.approx(np.percentile(np.arange(100.0), 95))
    assert names["Rising"].n == 100
    assert names["Rising"].period.start == date(2020, 1, 1)
    assert rep.skipped == ["Short"]
    text = rep.plain_summary()
    assert_plain_summary(text)
    assert "2/4" in text


def test_no_look_ahead():
    values = np.r_[np.sin(np.arange(80) / 3.0), 10.0 * np.ones(20)]
    s = {"Spike": pd.Series(values, index=IDX)}
    t = IDX[70].date()
    before = find_extremes(s, as_of=t)
    changed = {"Spike": pd.Series(np.r_[values[:71], -values[71:]], index=IDX)}
    assert before == find_extremes(changed, as_of=t)
    assert find_extremes(s).items[0].side == "high"


def test_nothing_extreme_summary_and_validation():
    s = {"Flat": pd.Series(np.r_[np.arange(60.0), 30.0], index=IDX[:61])}
    rep = find_extremes(s)
    assert rep.items == []
    assert_plain_summary(rep.plain_summary())
    many = {f"M{i}": pd.Series(np.arange(50.0) * (i + 1), index=IDX[:50]) for i in range(5)}
    rep_many = find_extremes(many)
    assert len(rep_many.items) == 5
    assert_plain_summary(rep_many.plain_summary())
    with pytest.raises(ValueError):
        find_extremes(s, low=60, high=40)
