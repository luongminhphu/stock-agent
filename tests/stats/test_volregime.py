"""Realised-volatility regime: definition, causal ranks, outcomes per regime."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.stats.episodes import forward_returns
from src.stats.volregime import (
    analyze_vol_regime,
    expanding_rank,
    realized_vol,
    regime_of,
)
from tests.stats.factories import (
    assert_plain_summary,
    perturb_after,
    random_frame,
)


def test_realized_vol_by_hand():
    frame = random_frame(100, seed=1)
    vol = realized_vol(frame.close, 20)
    logs = np.diff(np.log(frame.close.to_numpy()))
    assert vol.iloc[:20].isna().all()
    assert vol.iloc[20] == pytest.approx(np.std(logs[:20], ddof=1) * np.sqrt(250))
    assert vol.iloc[-1] == pytest.approx(np.std(logs[-20:], ddof=1) * np.sqrt(250))


def test_expanding_rank_matches_naive():
    values = pd.Series(np.random.default_rng(2).normal(size=200))
    values.iloc[:5] = np.nan
    rank = expanding_rank(values, 10)
    for i in range(len(values)):
        hist = values.iloc[: i + 1].dropna().to_numpy()
        if np.isnan(values.iloc[i]) or len(hist) < 10:
            assert np.isnan(rank.iloc[i])
        else:
            assert rank.iloc[i] == pytest.approx(np.mean(hist <= values.iloc[i]))


def test_regime_terciles():
    assert regime_of(0.2) == "thấp" and regime_of(1 / 3) == "thấp"
    assert regime_of(0.5) == "bình thường"
    assert regime_of(0.7) == "cao" and regime_of(1.0) == "cao"


def test_outcomes_partition_the_defined_days():
    frame = random_frame(1500, seed=3)
    rep = analyze_vol_regime(frame, horizons=(20,))
    rank = expanding_rank(realized_vol(frame.close), 250)
    known = rank.notna() & forward_returns(frame.close, 20).notna()
    assert sum(o.horizon(20).n_days for o in rep.outcomes) == int(known.sum())
    baselines = {o.horizon(20).baseline for o in rep.outcomes}
    assert len(baselines) == 1  # same baseline for every regime
    assert rep.regime == regime_of(rep.current_percentile)
    assert_plain_summary(rep.plain_summary())


@pytest.mark.parametrize("cut", [700, 1100])
def test_no_look_ahead(cut):
    frame = random_frame(1500, seed=4)
    t = frame.data.index[cut].date()
    a = analyze_vol_regime(frame, as_of=t)
    assert a == analyze_vol_regime(perturb_after(frame, t), as_of=t)


def test_short_history_rejected_and_small_sample_warned():
    with pytest.raises(ValueError):
        analyze_vol_regime(random_frame(200, seed=1))
    rep = analyze_vol_regime(random_frame(400, seed=1), min_history=100, horizons=(60,))
    assert rep.warnings()
    assert_plain_summary(rep.plain_summary())
