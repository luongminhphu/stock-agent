"""Point-in-time fundamentals never expose a value before its publication date."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from src.stats import FundamentalSnapshot, PitFundamentals
from tests.stats.factories import quarterly_pe


def _pit() -> PitFundamentals:
    return PitFundamentals(
        [
            FundamentalSnapshot(
                published_on=date(2024, 5, 15), period_end=date(2024, 3, 31), values={"pe": 12.0}
            ),
            FundamentalSnapshot(
                published_on=date(2024, 2, 14), period_end=date(2023, 12, 31), values={"pe": 10.0}
            ),
            FundamentalSnapshot(
                published_on=date(2024, 8, 14), period_end=date(2024, 6, 30), values={"pe": 15.0}
            ),
        ]
    )


def test_as_of_returns_latest_published_on_or_before_day():
    pit = _pit()
    assert pit.as_of(date(2024, 2, 13)) is None
    assert pit.value_as_of("pe", date(2024, 2, 14)) == 10.0
    # Period ended 31/03 but published 15/05: not visible on 14/05.
    assert pit.value_as_of("pe", date(2024, 5, 14)) == 10.0
    assert pit.value_as_of("pe", date(2024, 5, 15)) == 12.0
    assert pit.value_as_of("pe", date(2030, 1, 1)) == 15.0
    assert pit.history("pe", date(2024, 6, 1)) == [10.0, 12.0]


def test_series_matches_as_of_for_every_day():
    pit = _pit()
    idx = pd.bdate_range("2024-01-01", "2024-12-31")
    series = pit.series("pe", idx)
    for ts, value in series.items():
        expected = pit.value_as_of("pe", ts.date())
        assert (np.isnan(value) and expected is None) or value == expected


def test_value_published_after_t_never_used():
    """Changing or removing a snapshot published after t leaves every value on or before t intact."""
    base = quarterly_pe(seed=4)
    idx = pd.bdate_range("2017-01-02", "2023-12-29")
    rng = np.random.default_rng(9)
    for cut in rng.choice(len(base), size=8, replace=False):
        snaps = base.snapshots
        cutoff = snaps[cut].published_on
        tampered = [
            s
            if s.published_on < cutoff
            else s.model_copy(update={"values": {"pe": 999.0, "pb": 999.0}})
            for s in snaps
        ]
        before = idx[idx < pd.Timestamp(cutoff)]
        a = PitFundamentals(snaps)
        b = PitFundamentals(tampered)
        pd.testing.assert_series_equal(a.series("pe", before), b.series("pe", before))
        pd.testing.assert_series_equal(
            a.percentile_rank_series("pe", before, lookback=20, min_history=4),
            b.percentile_rank_series("pe", before, lookback=20, min_history=4),
        )


def test_percentile_rank_uses_only_past_values():
    pit = PitFundamentals(
        [
            FundamentalSnapshot(published_on=date(2020, 1, d), values={"pe": v})
            for d, v in zip((1, 2, 3, 4), (10.0, 20.0, 5.0, 15.0), strict=True)
        ]
    )
    idx = pd.DatetimeIndex(["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-04"])
    ranks = pit.percentile_rank_series("pe", idx, lookback=10, min_history=2)
    # day1: 1 value < min_history; day2: 20 among [10,20] -> 1.0; day3: 5 among [10,20,5] -> 1/3;
    # day4: 15 among [10,20,5,15] -> 3/4.
    assert np.isnan(ranks.iloc[0])
    assert ranks.iloc[1:].tolist() == [1.0, 1 / 3, 0.75]
