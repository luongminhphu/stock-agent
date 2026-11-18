"""Seasonality: monthly returns, t-tests, Benjamini–Hochberg (vs a manual calculation)."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from src.stats.seasonality import analyze_seasonality, benjamini_hochberg, monthly_returns
from tests.stats.factories import (
    assert_plain_summary,
    frame_from_closes,
    perturb_after,
    random_frame,
)


def test_bh_by_hand():
    # Sorted: .005 .01 .03 .04 .20 -> p*m/rank = .025 .025 .05 .05 .20 (already monotone).
    p = [0.01, 0.04, 0.03, 0.005, 0.20]
    assert benjamini_hochberg(p).tolist() == pytest.approx([0.025, 0.05, 0.05, 0.025, 0.20])
    # Step-up: .02*3/1=.06, .04*3/2=.06, .05*3/3=.05 -> cumulative min from the top: .05 .05 .05.
    assert benjamini_hochberg([0.02, 0.04, 0.05]).tolist() == pytest.approx([0.05, 0.05, 0.05])
    assert benjamini_hochberg([0.9, 0.95]).tolist() == pytest.approx([0.95, 0.95])
    assert benjamini_hochberg([0.6] * 3).max() <= 1.0
    assert benjamini_hochberg([]).size == 0


def test_bh_matches_scipy():
    p = np.random.default_rng(0).uniform(size=17) ** 2
    assert benjamini_hochberg(p) == pytest.approx(sps.false_discovery_control(p, method="bh"))


def test_monthly_returns_drop_first_and_last_month():
    idx = pd.DatetimeIndex(
        [
            "2020-01-30",
            "2020-01-31",
            "2020-02-27",
            "2020-02-28",
            "2020-03-30",
            "2020-03-31",
            "2020-04-01",
        ]
    )
    frame = frame_from_closes([90, 100, 105, 110, 120, 121, 500], index=idx)
    out = monthly_returns(frame.close)
    assert out.tolist() == pytest.approx([0.10, 0.10])  # Feb 110/100, Mar 121/110; April dropped
    assert list(out.index.month) == [2, 3]


def _march_effect_frame() -> pd.Series:
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2008-01-01", "2024-12-31", name="date")
    drift = np.where(idx.month == 3, 0.10 / 21, 0.0)
    return pd.Series(100 * np.exp(np.cumsum(drift + rng.normal(0, 0.005, len(idx)))), index=idx)


def test_march_effect_survives_bh():
    closes = _march_effect_frame()
    rep = analyze_seasonality(frame_from_closes(closes.to_numpy(), index=closes.index))
    # The March drift also lifts the mean daily return of every weekday, so only months are checked.
    assert [b.label for b in rep.months if b.significant] == ["tháng 3"]
    march = rep.months[2]
    assert march.hits == march.n and march.n == 17
    assert march.p_adjusted is not None and march.p_value is not None
    assert march.p_adjusted >= march.p_value
    text = rep.plain_summary()
    assert_plain_summary(text)
    assert "tháng 3" in text and "kém tin cậy" in text


def test_p_values_are_scipy_ttests():
    frame = random_frame(1500, seed=2)
    rep = analyze_seasonality(frame)
    daily = frame.close.pct_change().dropna()
    monday = daily[daily.index.weekday == 0].to_numpy()
    assert rep.weekdays[0].p_value == pytest.approx(sps.ttest_1samp(monday, 0.0).pvalue)
    assert rep.weekdays[0].n == monday.size


def test_noise_has_no_survivor_and_says_so():
    rep = analyze_seasonality(random_frame(1500, seed=2))
    assert rep.survivors == []
    text = rep.plain_summary()
    assert_plain_summary(text)
    assert "không tháng nào và không thứ nào" in text
    assert rep.warnings()  # < 30 years per month
    assert len(rep.detail_lines()) == 17


def test_no_look_ahead():
    frame = random_frame(1500, seed=3)
    t = date(2021, 6, 15)
    assert analyze_seasonality(frame, as_of=t) == analyze_seasonality(
        perturb_after(frame, t), as_of=t
    )
