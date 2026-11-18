"""Event study: base session, horizons, abnormal returns, overlap and look-ahead rules."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from src.stats.common import Unavailable
from src.stats.events import AbnormalReturns, event_study
from tests.stats.factories import (
    assert_plain_summary,
    frame_from_closes,
    perturb_after,
    random_frame,
)

# Sessions from Wed 2020-01-01: idx 0..11 -> 01,02,03,06,07,08,09,10,13,14,15,16 January.
CLOSES = [100.0 + i for i in range(12)]
MARKET = [1000.0 + 10 * i for i in range(12)]


def test_returns_and_abnormal_by_hand():
    frame = frame_from_closes(CLOSES)
    market = frame_from_closes(MARKET, ticker="VNINDEX")
    # Event on Mon 06/01 (idx 3): base = Fri 03/01 (idx 2, close 102).
    rep = event_study(frame, [date(2020, 1, 6)], market=market, horizons=(1, 5))
    h1, h5 = rep.horizon(1), rep.horizon(5)
    assert h1.returns.p50 == pytest.approx(103 / 102 - 1)
    assert h5.returns.p50 == pytest.approx(107 / 102 - 1)
    assert isinstance(h5.abnormal, AbnormalReturns)
    assert h5.abnormal.mean == pytest.approx((107 / 102 - 1) - (1070 / 1020 - 1))
    assert h1.event_dates == [date(2020, 1, 3)]
    # Baseline = every day's forward return over the horizon.
    assert h1.baseline.n == 11 and h5.baseline.n == 7
    assert_plain_summary(rep.plain_summary())
    assert rep.warnings()  # 1 event < 30


def test_weekend_event_uses_last_session_before():
    frame = frame_from_closes(CLOSES)
    rep = event_study(frame, [date(2020, 1, 4)], horizons=(1,))  # Saturday
    assert rep.horizon(1).event_dates == [date(2020, 1, 3)]
    assert isinstance(rep.horizon(1).abnormal, Unavailable)


def test_incomplete_windows_future_events_and_overlap():
    frame = frame_from_closes(CLOSES)
    events = [date(2020, 1, 6), date(2020, 1, 7), date(2020, 1, 15), date(2021, 1, 1)]
    rep = event_study(frame, events, horizons=(1, 5))
    assert rep.n_ignored_after_as_of == 1  # 2021 is after the last session
    # h=1: bases idx 2, 3, 9 -> all complete, no overlap.
    assert rep.horizon(1).n == 3
    # h=5: idx 9 + 5 > 11 has no outcome yet; idx 2 and 3 overlap -> only idx 2 is kept.
    h5 = rep.horizon(5)
    assert (h5.n_eligible, h5.n) == (2, 1)
    assert h5.event_dates == [date(2020, 1, 3)]


def test_no_look_ahead():
    frame = random_frame(900, seed=9)
    market = random_frame(900, seed=10, ticker="VNINDEX")
    events = [d.date() for d in frame.data.index[30::45]]
    t = frame.data.index[600].date()
    a = event_study(frame, events, market=market, as_of=t)
    b = event_study(
        perturb_after(frame, t), events, market=perturb_after(market, t, seed=5), as_of=t
    )
    assert a == b
    assert all(d <= t for h in a.horizons for d in h.event_dates)


def test_many_events_summary_and_empty():
    frame = random_frame(2500, seed=11)
    events = [d.date() for d in frame.data.index[10::40]]
    rep = event_study(frame, events, market=random_frame(2500, seed=12, ticker="VNINDEX"))
    assert rep.horizon(20).n >= 30 and not rep.horizon(20).small_sample
    r = rep.horizon(20).returns
    assert r.p10 is not None and r.p50 is not None and r.p90 is not None
    assert r.p10 <= r.p50 <= r.p90
    assert_plain_summary(rep.plain_summary())
    assert_plain_summary(rep.plain_summary(5))
    empty = event_study(frame, [])
    assert empty.period is None
    assert_plain_summary(empty.plain_summary())
    with pytest.raises(ValueError):
        event_study(frame, events, horizons=(0,))
    assert np.isfinite(rep.horizon(1).baseline.p50 or 0.0)
