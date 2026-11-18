"""Shared building blocks of the step-2 analyses."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.stats import ForbiddenLanguageError
from src.stats.common import (
    Period,
    Quantiles,
    horizon_stats,
    money,
    number,
    percentile_rank,
    small_sample_note,
    summary,
)
from src.stats.conditions import EvalContext, PriceVsMA
from src.stats.returns import conditional_returns
from tests.stats.factories import random_frame


def test_quantiles_match_numpy_and_drop_nan():
    arr = np.random.default_rng(3).normal(size=101)
    q = Quantiles.of(np.append(arr, np.nan))
    assert q.n == 101
    assert (q.p10, q.p50, q.p90) == tuple(np.percentile(arr, [10, 50, 90]))
    assert Quantiles.of([]).p50 is None


def test_percentile_rank_is_share_lower_or_equal():
    assert percentile_rank([1, 2, 3, 4], 3) == 0.75
    assert percentile_rank([1, 2, 3, 4], 0) == 0.0
    assert percentile_rank([], 1) is None


def test_summary_enforces_two_sentences_and_language():
    assert summary("Một câu.", "Hai câu.") == "Một câu. Hai câu."
    with pytest.raises(ValueError):
        summary("Một.", "Hai.", "Ba.")
    with pytest.raises(ForbiddenLanguageError):
        summary("Giá sẽ tăng.")


def test_formatting():
    assert number(-0.5) == "−0,50"
    assert money(1.2e9) == "1,2 tỷ đồng"
    assert money(-2e9) == "−2,0 tỷ đồng"
    assert money(3_500_000) == "3,5 triệu đồng"
    assert money(12_345) == "12.345 đồng"
    assert small_sample_note(31) == ""
    assert small_sample_note(0) == ""
    assert "kém tin cậy" in small_sample_note(12)
    assert Period.of(pd.DatetimeIndex([])) is None


def test_horizon_stats_matches_engine_for_one_ticker():
    frame = random_frame(700, seed=4)
    cond = PriceVsMA(window=50, side="above")
    raw, defined = cond.signal(frame, EvalContext())
    ours = horizon_stats(frame, raw, defined, 20)
    engine = conditional_returns("AAA", cond, frames={"AAA": frame}, horizons=(20,)).horizon(20)
    assert ours == engine
