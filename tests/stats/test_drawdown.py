"""Drawdown, its percentile and recovery episodes (hand-computed on a tiny series)."""

from __future__ import annotations

from datetime import date

import pytest

from src.stats.drawdown import analyze_drawdown, drawdown_episodes, drawdown_series
from tests.stats.factories import (
    assert_plain_summary,
    frame_from_closes,
    perturb_after,
    random_frame,
)

# Sessions 2020-01-01 (Wed) ... running max 100,110,110,110,121,121,130,130,130.
CLOSES = [100, 110, 99, 88, 121, 120, 130, 117, 100]


def test_drawdown_series_by_hand():
    frame = frame_from_closes(CLOSES)
    dd = drawdown_series(frame.close).tolist()
    assert dd == pytest.approx([0, 0, -0.1, -0.2, 0, 120 / 121 - 1, 0, -0.1, 100 / 130 - 1])


def test_episodes_by_hand():
    frame = frame_from_closes(CLOSES)
    eps = drawdown_episodes(frame.close, 0.10)
    # 110 -> 88 -> 121 (recovered one session after the trough); 121 -> 120 is too shallow;
    # 130 -> 100 is still under water.
    assert len(eps) == 2
    first, last = eps
    assert first.peak_date == date(2020, 1, 2)
    assert first.trough_date == date(2020, 1, 6)
    assert first.recovery_date == date(2020, 1, 7)
    assert first.depth == pytest.approx(-0.2)
    assert (first.sessions_to_trough, first.recovery_sessions) == (2, 1)
    assert last.recovery_date is None and last.recovery_sessions is None
    assert last.depth == pytest.approx(100 / 130 - 1)
    assert len(drawdown_episodes(frame.close, 0.005)) == 3


def test_report_by_hand():
    rep = analyze_drawdown(frame_from_closes(CLOSES))
    assert rep.current_drawdown == pytest.approx(100 / 130 - 1)
    assert rep.running_high == 130 and rep.running_high_date == date(2020, 1, 9)
    assert rep.n_as_deep == 1 and rep.n_sessions == 9
    assert rep.current_percentile == pytest.approx(1 / 9)
    assert (rep.n_recovered, rep.n_unrecovered) == (1, 1)
    assert rep.recovery_sessions.n == 1 and rep.recovery_sessions.p50 == 1
    assert rep.warnings()  # 1 recovered episode < 30
    assert_plain_summary(rep.plain_summary())
    assert "1 đợt chưa về lại đỉnh" in rep.plain_summary()
    assert "kém tin cậy" in rep.plain_summary()


def test_episode_recovered_after_as_of_counts_as_unrecovered():
    frame = frame_from_closes(CLOSES)
    at = analyze_drawdown(frame, as_of=date(2020, 1, 6))
    assert at.n_recovered == 0 and at.n_unrecovered == 1
    assert at.current_drawdown == pytest.approx(-0.2)


@pytest.mark.parametrize("cut", [300, 555, 799])
def test_no_look_ahead(cut):
    frame = random_frame(1200, seed=5)
    t = frame.data.index[cut].date()
    assert analyze_drawdown(frame, as_of=t) == analyze_drawdown(perturb_after(frame, t), as_of=t)
    assert analyze_drawdown(frame, as_of=t) == analyze_drawdown(frame.until(t))


def test_at_high_and_validation():
    rep = analyze_drawdown(frame_from_closes([100, 101, 102]))
    assert rep.current_drawdown == 0
    assert_plain_summary(rep.plain_summary())
    with pytest.raises(ValueError):
        analyze_drawdown(frame_from_closes([100, 101]), min_depth=0)
    with pytest.raises(ValueError):
        analyze_drawdown(frame_from_closes([100, 101]), as_of=date(2000, 1, 1))


def test_long_history_summary():
    rep = analyze_drawdown(random_frame(3000, seed=8), min_depth=0.05)
    assert rep.n_recovered + rep.n_unrecovered == len(rep.episodes)
    assert all(e.depth <= -0.05 for e in rep.episodes)
    assert_plain_summary(rep.plain_summary())
    assert len(rep.detail_lines()) == 3
