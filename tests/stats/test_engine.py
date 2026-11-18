"""Episodes, distributions, baseline and universe aggregation of conditional_returns."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from src.stats import (
    EvalContext,
    PriceVsMA,
    ReturnOver,
    Universe,
    conditional_returns,
)
from src.stats.episodes import episode_returns, forward_returns, select_episodes
from src.stats.report import SMALL_SAMPLE, Distribution
from tests.stats.factories import frame_from_closes, random_frame


def test_select_episodes_never_overlaps():
    signal = np.array([1, 1, 1, 0, 1, 1, 0, 0, 1, 1, 1, 1], dtype=bool)
    assert select_episodes(signal, 3).tolist() == [0, 4, 8, 11]
    assert select_episodes(signal, 1).tolist() == np.flatnonzero(signal).tolist()


@pytest.mark.parametrize("horizon", [1, 5, 20, 60])
def test_episodes_are_spaced_by_at_least_horizon(horizon):
    rng = np.random.default_rng(horizon)
    for _ in range(20):
        signal = rng.random(500) < rng.uniform(0.05, 0.9)
        starts = select_episodes(signal, horizon)
        assert signal[starts].all()
        assert (np.diff(starts) >= horizon).all()
        # Greedy: every skipped signal day lies inside the window of the previous episode.
        for pos in np.flatnonzero(signal):
            prior = starts[starts <= pos]
            assert pos in starts or pos < prior[-1] + horizon


def test_forward_return_is_close_to_close():
    frame = frame_from_closes([100, 110, 99, 121])
    assert forward_returns(frame.close, 2).tolist()[:2] == pytest.approx([-0.01, 0.1])
    assert forward_returns(frame.close, 2).iloc[2:].isna().all()


def test_episode_returns_only_with_known_outcome():
    frame = frame_from_closes([100, 110, 121, 133.1, 146.41])
    signal = pd.Series(True, index=frame.data.index)
    returns, starts, n_days = episode_returns(frame.close, signal, 2)
    assert returns.tolist() == pytest.approx([0.21, 0.21])
    assert [d.date() for d in starts] == [date(2020, 1, 1), date(2020, 1, 3)]
    assert n_days == 3  # the last 2 days have no outcome yet


def test_distribution_percentiles_match_numpy():
    arr = np.random.default_rng(7).normal(0.01, 0.05, 137)
    d = Distribution.from_returns(arr)
    p10, p50, p90 = np.percentile(arr, [10, 50, 90])
    assert (d.p10, d.p50, d.p90) == (p10, p50, p90)
    assert d.mean == pytest.approx(arr.mean())
    assert d.hits == int((arr > 0).sum())
    assert d.hit_rate == pytest.approx(d.hits / 137)


def test_distribution_empty():
    d = Distribution.from_returns(np.empty(0))
    assert d.n == 0 and d.p50 is None and d.hit_rate is None


def test_conditional_returns_matches_manual_computation():
    frame = random_frame(900, seed=11)
    cond = PriceVsMA(window=50, side="above")
    result = conditional_returns("AAA", cond, frames={"AAA": frame}, horizons=(20,))
    h = result.horizon(20)

    close = frame.close
    ma = close.rolling(50).mean()
    fwd = close.shift(-20) / close - 1
    signal = (close > ma).to_numpy() & fwd.notna().to_numpy()
    starts = select_episodes(signal, 20)
    episodes = fwd.to_numpy()[starts]
    assert h.n_episodes == len(episodes)
    assert h.n_days == int(signal.sum())
    assert h.p50 == np.percentile(episodes, 50)
    assert h.hits == int((episodes > 0).sum())

    # Baseline: every day with a defined MA50 and a known 20-session outcome.
    base = fwd[ma.notna() & fwd.notna()].to_numpy()
    assert h.baseline.n == len(base)
    assert h.baseline.p50 == np.percentile(base, 50)
    assert h.baseline.hit_rate == pytest.approx((base > 0).mean())
    assert h.diff_p50 == pytest.approx(h.p50 - h.baseline.p50)
    assert h.diff_hit_rate == pytest.approx(h.hit_rate - h.baseline.hit_rate)

    assert h.period_start == frame.data.index[49].date()
    assert h.period_end == frame.end
    assert result.survivorship_bias is False
    assert result.percentile_method == "linear"


def test_small_sample_flag_threshold():
    frame = random_frame(900, seed=12)
    rare = ReturnOver(lookback=5, op="lte", threshold=-0.12)
    common = PriceVsMA(window=20, side="above")
    r_rare = conditional_returns("AAA", rare, frames={"AAA": frame}, horizons=(20,))
    r_common = conditional_returns("AAA", common, frames={"AAA": frame}, horizons=(5,))
    assert r_rare.horizon(20).n_episodes < SMALL_SAMPLE and r_rare.horizon(20).small_sample
    assert r_common.horizon(5).n_episodes >= SMALL_SAMPLE
    assert not r_common.horizon(5).small_sample


def test_condition_never_true_gives_empty_stats_but_baseline():
    frame = random_frame(400, seed=1)
    never = ReturnOver(lookback=1, op="gte", threshold=5.0)
    h = conditional_returns("AAA", never, frames={"AAA": frame}, horizons=(20,)).horizon(20)
    assert h.n_episodes == 0 and h.p50 is None and h.small_sample
    assert h.baseline.n > 0


def test_universe_pools_tickers_and_flags_survivorship():
    frames = {t: random_frame(700, seed=i, ticker=t) for i, t in enumerate(["AAA", "BBB", "CCC"])}
    cond = PriceVsMA(window=20, side="below")
    uni = conditional_returns(
        Universe("Thử", ("AAA", "BBB", "CCC", "ZZZ")), cond, frames=frames, horizons=(5, 20)
    )
    singles = {t: conditional_returns(t, cond, frames=frames, horizons=(5, 20)) for t in frames}
    for h in (5, 20):
        hs = uni.horizon(h)
        assert hs.n_episodes == sum(s.horizon(h).n_episodes for s in singles.values())
        assert hs.n_days == sum(s.horizon(h).n_days for s in singles.values())
        assert hs.baseline.n == sum(s.horizon(h).baseline.n for s in singles.values())
        assert uni.n_episodes_by_ticker["BBB"][h] == singles["BBB"].horizon(h).n_episodes
        pooled = np.concatenate(
            [
                episode_returns(frames[t].close, cond.evaluate(frames[t], EvalContext()), h)[0]
                for t in ("AAA", "BBB", "CCC")
            ]
        )
        assert hs.p50 == np.percentile(pooled, 50)
    assert uni.is_universe and uni.survivorship_bias
    assert uni.tickers == ["AAA", "BBB", "CCC"]
    assert uni.missing_tickers == ["ZZZ"]
    assert "Chỉ gồm mã đang niêm yết, kết quả có thể đẹp hơn thực tế." in uni.warnings()


def test_single_ticker_without_frame_raises():
    with pytest.raises(KeyError):
        conditional_returns("AAA", PriceVsMA(window=5, side="above"), frames={})


@pytest.mark.parametrize("horizons", [(), (0,), (-5, 20)])
def test_invalid_horizons_rejected(horizons):
    frame = random_frame(100)
    with pytest.raises(ValueError):
        conditional_returns(
            "AAA", PriceVsMA(window=5, side="above"), frames={"AAA": frame}, horizons=horizons
        )


def test_result_serialises_condition_as_json():
    frame = random_frame(300)
    result = conditional_returns(
        "AAA", PriceVsMA(window=5, side="above"), frames={"AAA": frame}, horizons=(5,)
    )
    dumped = result.model_dump(mode="json")
    assert dumped["condition"] == {"type": "price_vs_ma", "window": 5, "side": "above"}
