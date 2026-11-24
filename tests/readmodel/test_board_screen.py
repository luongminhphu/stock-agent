"""readmodel.board_screen — natural frequency, plan lights, v2 ratios, partial panels."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker
from structlog.testing import capture_logs

from src.readmodel import board_screen
from src.readmodel.board_screen import (
    BoardScreenQuery,
    PlanLight,
    natural_wins,
    pick_plan,
    screen_row,
    screen_summary,
)
from src.readmodel.position_board import BoardInputs, BoardRow
from tests.readmodel.test_stories_query import FakeStats, Report, SlowStats, report


@dataclass
class Out:
    episodes: int
    raw_win_rate: float | None


@dataclass
class R:
    outcomes: dict[int, Out] = field(default_factory=dict)


def plan(i: int, light: str | None) -> PlanLight:
    return PlanLight(i, light, f"plan {i}", None, 90.0, 130.0)


def test_natural_wins_matches_the_posterior_input() -> None:
    # win_prob is shrunk (0.625 for 11 episodes); the natural frequency is round(raw·n).
    assert natural_wins(R({60: Out(11, 0.6364)})) == 7
    assert natural_wins(R({60: Out(14, 9 / 14)})) == 9
    assert natural_wins(R({60: Out(0, None)})) is None
    assert natural_wins(R({})) is None
    assert natural_wins(None) is None


def test_pick_plan_shows_the_most_urgent_light() -> None:
    assert pick_plan([plan(1, "xanh"), plan(2, "do"), plan(3, "vang")]).id == 2
    assert pick_plan([plan(5, None), plan(4, "xam")]).id == 4
    assert pick_plan([]) is None


def row(**kw: Any) -> BoardRow:
    base: dict[str, Any] = dict(ticker="FPT", in_portfolio=True, in_watchlist=False)
    base.update(kw)
    return BoardRow(**base)


def test_screen_row_uses_ratios_and_hides_error_text() -> None:
    r = row(
        weight=46.43,
        pnl_pct=5.33,
        episodes=11,
        win_prob=0.625,
        base_win=0.4374,
        error="provider said: secret-token-123",
    )
    out = screen_row(r, 7, plan(1, "xanh"))
    assert out["weight"] == pytest.approx(0.4643)
    assert out["pnl"] == pytest.approx(0.0533)
    assert out["evidence"]["wins"] == 7 and out["evidence"]["episodes"] == 11
    assert out["evidence_error"] is True
    assert "secret-token" not in repr(out)
    assert out["plan"]["light"] == "xanh"
    assert screen_row(row(), None, None)["plan"] is None


def test_screen_summary_counts_lights_and_natural_frequency() -> None:
    rows = [
        row(ticker="FPT", market_value=100, episodes=14, win_prob=0.6),
        row(ticker="HPG", market_value=100, episodes=8, win_prob=0.5),
        row(ticker="MWG", market_value=100, episodes=3),
        row(ticker="VNM", in_portfolio=False, in_watchlist=True, episodes=26),
    ]
    out_rows = [
        screen_row(rows[0], 9, plan(1, "xanh")),
        screen_row(rows[1], 4, plan(2, "vang")),
        screen_row(rows[2], None, None),
        screen_row(rows[3], 18, None),
    ]
    s = screen_summary(rows, out_rows)
    assert s["plan_lights"] == {"xanh": 1, "vang": 1, "do": 0, "none": 1}
    assert (s["holdings_wins"], s["holdings_episodes"]) == (13, 22)  # watchlist excluded
    assert s["holdings"] == 3 and s["watchlist_only"] == 1


class FakeQuery(BoardScreenQuery):
    def __init__(
        self, board: Any, plans: Any, sessions: Any = lambda: None, stats: Any = None
    ) -> None:
        super().__init__(sessions, None, None, stats)
        self._b, self._p = board, plans

    async def _board(self, user_id: str) -> Any:
        if isinstance(self._b, Exception):
            raise self._b
        return self._b

    async def _plans(self, user_id: str) -> Any:
        if isinstance(self._p, Exception):
            raise self._p
        return self._p


@dataclass
class Pos:
    ticker: str
    qty: float
    avg_cost: float


def inputs(quotes_ok: bool = True) -> BoardInputs:
    return BoardInputs([Pos("FPT", 1000, 118295.0)], ["VNM"], {"FPT": 124600.0}, {}, {}, quotes_ok)


async def test_run_plans_panel_failure_is_partial() -> None:
    data, partial = await FakeQuery(inputs(), RuntimeError("db down")).run("u", date(2026, 11, 14))
    assert partial == ["plans"]
    assert [r["ticker"] for r in data["rows"]] == ["FPT", "VNM"]
    assert all(r["plan"] is None for r in data["rows"])


async def test_run_reports_missing_quotes_and_attaches_plans() -> None:
    data, partial = await FakeQuery(inputs(quotes_ok=False), {"FPT": [plan(3, "do")]}).run(
        "u", date(2026, 11, 14)
    )
    assert partial == ["quotes"]
    assert data["rows"][0]["plan"]["light"] == "do"
    assert data["summary"]["plan_lights"]["do"] == 1


async def test_run_board_failure_raises() -> None:
    with pytest.raises(RuntimeError):
        await FakeQuery(RuntimeError("boom"), {}).run("u", date(2026, 11, 14))


@dataclass
class BoardReport(Report):
    outcomes: dict[int, Out] = field(default_factory=dict)
    suggestion: str = "TRUNG_TINH"
    confidence: str = "trung_binh"
    state: dict[str, str] = field(default_factory=dict)
    matched_on: tuple[str, ...] = ()


def story_inputs() -> BoardInputs:
    i = inputs()
    i.reports["FPT"] = BoardReport(report().analogs)
    return i


async def test_rows_carry_stories(engine: Any) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    q = FakeQuery(story_inputs(), {}, factory, FakeStats())
    data, partial = await q.run("u", date(2026, 11, 14))
    assert partial == []
    kinds = {r["ticker"]: [s["kind"] for s in r["stories"]] for r in data["rows"]}
    assert kinds == {"FPT": ["calm"], "VNM": ["no_history"]}
    # without a stats service the rows still carry an (empty) story list
    data, _ = await FakeQuery(inputs(), {}).run("u", date(2026, 11, 14))
    assert all(r["stories"] == [] for r in data["rows"])


async def test_stories_failure_is_partial(engine: Any) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    q = FakeQuery(story_inputs(), {}, factory, FakeStats(fail=True))
    data, partial = await q.run("u", date(2026, 11, 14))
    assert partial == ["stories"]
    assert [r["ticker"] for r in data["rows"]] == ["FPT", "VNM"]
    assert all(r["stories"] == [] for r in data["rows"])
    assert "secret-token" not in repr(data)


class FailOnVNM(FakeStats):
    async def momentum(self, t: str) -> Any:
        if t == "VNM":
            raise RuntimeError("provider said: secret-token-123")
        return await super().momentum(t)


async def test_one_failing_row_keeps_the_others(engine: Any) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    i = story_inputs()
    i.watchlist.append("HPG")
    q = FakeQuery(i, {}, factory, FailOnVNM())
    data, partial = await q.run("u", date(2026, 11, 14))
    assert partial == ["stories"]
    kinds = {r["ticker"]: [s["kind"] for s in r["stories"]] for r in data["rows"]}
    assert kinds == {"FPT": ["calm"], "VNM": [], "HPG": ["no_history"]}


async def test_row_with_evidence_error_has_no_stories(engine: Any) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    i = story_inputs()
    i.errors["VNM"] = "baserate down"
    data, partial = await FakeQuery(i, {}, factory, FakeStats()).run("u", date(2026, 11, 14))
    assert partial == []
    by_t = {r["ticker"]: r for r in data["rows"]}
    assert by_t["VNM"]["stories"] == [] and by_t["VNM"]["evidence_error"] is True
    assert [s["kind"] for s in by_t["FPT"]["stories"]] == ["calm"]


async def test_slow_stories_time_out_as_partial(engine: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(board_screen, "STORIES_BUDGET_S", 0.05)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    q = FakeQuery(story_inputs(), {}, factory, SlowStats())
    with capture_logs() as logs:
        data, partial = await q.run("u", date(2026, 11, 14))
    assert partial == ["stories"]
    assert all(r["stories"] == [] for r in data["rows"])
    assert {"panel": "stories", "error_type": "TimeoutError"}.items() <= logs[-1].items()
