from __future__ import annotations

from datetime import date, timedelta

import pytest

from src.stats.common import Period
from src.stats.language import check_plain_language
from src.stats.momentum import ChaseOutcome, MomentumReport
from src.stats.stories import BasisInput, Precedent, StoryInputs, build_stories


def _momentum(hot: bool = True, ret: float = 0.153, pct: float = 0.96) -> MomentumReport:
    return MomentumReport(
        ticker="FPT",
        period=Period(start=date(2015, 1, 1), end=date(2026, 11, 20)),
        window=20,
        current_return=ret,
        current_percentile=pct,
        is_hot=hot,
        n_history=2900,
    )


def _precedents(n: int = 14, wins: int = 9, worst: float = -0.12) -> list[Precedent]:
    out = []
    for i in range(n):
        out.append(
            Precedent(
                entry_date=date(2015, 1, 5) + timedelta(days=200 * i),
                ret=0.05 if i < wins else -0.03,
                max_drawdown=worst if i == 3 else -0.02,
            )
        )
    return out


def _chases(n: int) -> list[ChaseOutcome]:
    return [
        ChaseOutcome(
            ticker="FPT",
            buy_date=date(2024, 1, 1) + timedelta(days=30 * i),
            ret=0.04 if i % 3 == 0 else -0.06 - i / 100,
            sessions=60,
            complete=True,
        )
        for i in range(n)
    ]


def _kinds(inp: StoryInputs) -> list[str]:
    return [s.kind for s in build_stories(inp)]


def test_priority_order_and_limit():
    inp = StoryInputs(
        subject="FPT",
        precedents=_precedents(),
        momentum=_momentum(),
        pe_percentile=0.15,
        vol_regime="cao",
        held=True,
        pnl=-0.08,
        typical_drawdown=-0.12,
    )
    assert _kinds(inp) == ["my_position", "hot_run", "cheap_dear"]


def test_ticker_evidence_from_precedents():
    precedents = _precedents(14, 9, -0.12)
    precedents[-1] = Precedent(entry_date=date(2023, 3, 15), ret=-0.01, max_drawdown=-0.05)
    precedents[-2] = Precedent(entry_date=date(2022, 6, 1), ret=0.0, max_drawdown=-0.03)
    out = build_stories(StoryInputs(subject="FPT", precedents=precedents, momentum=_momentum()))
    ev = out[0].evidence
    assert out[0].kind == "hot_run" and ev is not None
    assert ev.n == 14 and ev.wins == 9
    assert ev.last_date == date(2023, 3, 15)
    assert ev.worst_dip == -0.12
    assert ev.small_sample is True


def test_hot_run_headline_says_about_one_month():
    (s,) = build_stories(StoryInputs(subject="FPT", precedents=_precedents(), momentum=_momentum()))
    assert s.kind == "hot_run" and "trong khoảng 1 tháng." in s.headline


def test_no_hot_run_when_hot_return_not_positive():
    for ret in (0.0, -0.02):
        inp = StoryInputs(subject="FPT", precedents=_precedents(), momentum=_momentum(ret=ret))
        out = build_stories(inp)
        assert "hot_run" not in [s.kind for s in out]
        assert all("tăng nóng" not in s.headline for s in out if s.kind != "my_habit")


def test_my_habit_needs_hot_and_three_chases():
    base = {"subject": "FPT", "precedents": _precedents()}
    assert "my_habit" not in _kinds(StoryInputs(**base, momentum=_momentum(), chases=_chases(2)))
    out = build_stories(StoryInputs(**base, momentum=_momentum(), chases=_chases(6)))
    habit = out[0]
    assert habit.kind == "my_habit" and habit.personal is True
    assert habit.evidence is not None and habit.evidence.n == 5
    chases = sorted(_chases(6), key=lambda c: c.buy_date)[-5:]
    assert habit.evidence.wins == sum(c.ret > 0 for c in chases)
    assert habit.evidence.last_date == chases[-1].buy_date
    assert habit.evidence.worst_dip == min(c.ret for c in chases)
    assert "my_habit" not in _kinds(
        StoryInputs(**base, momentum=_momentum(hot=False), chases=_chases(6))
    )


def test_my_habit_all_complete_has_no_open_note():
    inp = StoryInputs(subject="FPT", momentum=_momentum(), chases=_chases(5))
    habit = build_stories(inp)[0]
    assert habit.numbers["open_chases"] == 0
    assert "chưa đủ" not in habit.headline


def test_my_habit_flags_open_chases_in_headline():
    chases = _chases(5)
    chases[-1] = chases[-1].model_copy(update={"complete": False, "sessions": 12})
    chases[-2] = chases[-2].model_copy(update={"complete": False, "sessions": 40})
    habit = build_stories(StoryInputs(subject="FPT", momentum=_momentum(), chases=chases))[0]
    assert habit.kind == "my_habit"
    assert habit.evidence is not None and habit.evidence.n == 5  # open chases still counted
    assert habit.numbers["open_chases"] == 2
    assert "(2 lần chưa đủ 3 tháng)" in habit.headline
    assert len(habit.headline) <= 120
    check_plain_language(habit.headline)


def test_calm_when_nothing_notable():
    out = build_stories(
        StoryInputs(subject="FPT", precedents=_precedents(), momentum=_momentum(hot=False))
    )
    assert len(out) == 1
    assert out[0].kind == "calm" and out[0].evidence is None and out[0].personal is False
    assert "FPT" in out[0].headline


def test_no_history_when_no_precedents():
    out = build_stories(StoryInputs(subject="FPT", momentum=None, pe_percentile=0.1))
    assert [s.kind for s in out] == ["no_history"]
    assert out[0].evidence is None


def test_basis_story_without_precedents():
    out = build_stories(
        StoryInputs(subject="VN30", basis=BasisInput(current=-12.4, percentile=0.95, samples=240))
    )
    assert [s.kind for s in out] == ["basis"]
    ev = out[0].evidence
    assert ev is not None and ev.n == 240 and ev.small_sample is False
    assert ev.wins is None and ev.last_date is None and ev.worst_dip is None


def test_numbers_are_json_friendly():
    out = build_stories(
        StoryInputs(
            subject="FPT", precedents=_precedents(), momentum=_momentum(), chases=_chases(4)
        )
    )
    for s in out:
        dumped = s.model_dump(mode="json")
        assert all(
            isinstance(v, int | float | str | type(None)) for v in dumped["numbers"].values()
        )


_ALL_CASES = {
    "my_habit": {"momentum": _momentum(), "chases": _chases(5)},
    "my_habit_all_wins": {
        "momentum": _momentum(),
        "chases": [c.model_copy(update={"ret": 0.0}) for c in _chases(3)],
    },
    "my_habit_open": {
        "momentum": _momentum(),
        "chases": [c.model_copy(update={"complete": False}) for c in _chases(5)],
    },
    "my_position_within": {"held": True, "pnl": -0.08, "typical_drawdown": -0.12},
    "my_position_beyond": {"held": True, "pnl": -0.995, "typical_drawdown": -0.12},
    "hot_run": {"momentum": _momentum(ret=1.234)},
    "hot_run_negative": {"momentum": _momentum(ret=-0.02, pct=0.9)},
    "deep_drop": {"drawdown": -0.654, "drawdown_percentile": 0.0},
    "deep_drop_no_value": {"drawdown_percentile": 0.1},
    "basis_high": {"basis": BasisInput(current=12.35, percentile=1.0, samples=12345)},
    "basis_low": {"basis": BasisInput(current=-8.0, percentile=0.0, samples=3)},
    "hard_exit": {"held": True, "exit_sessions": 1234},
    "cheap": {"pe_percentile": 0.0},
    "dear": {"pe_percentile": 0.8},
    "wild": {"vol_regime": "cao"},
    "calm": {},
}


@pytest.mark.parametrize("case", list(_ALL_CASES))
@pytest.mark.parametrize("n", [1, 999])
def test_all_headlines_plain(case, n):
    worst = 0.0 if n == 1 else -0.999
    inp = StoryInputs(subject="VN-Index", precedents=_precedents(n, 0, worst), **_ALL_CASES[case])
    out = build_stories(inp, limit=10)
    assert out
    for s in out:
        check_plain_language(s.headline)
        assert len(s.headline) <= 120, s.headline
        assert "P90" not in s.headline and "percentile" not in s.headline.lower()


def test_no_history_headline_plain():
    (s,) = build_stories(StoryInputs(subject="VN-Index"))
    check_plain_language(s.headline)
    assert len(s.headline) <= 120
