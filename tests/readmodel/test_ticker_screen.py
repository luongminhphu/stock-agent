"""readmodel.ticker_screen — panel shaping, natural frequency, partial panels."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker
from structlog.testing import capture_logs

from src.readmodel import ticker_screen
from src.readmodel.ticker_screen import (
    TickerScreenQuery,
    evidence_out,
    journal_out,
    plan_out,
    position_out,
    quote_out,
)
from src.watchlist.models import WatchlistItem
from tests.readmodel.test_stories_query import FakeStats, SlowStats, report

T0 = datetime(2026, 11, 14, 7, 5, tzinfo=UTC)


@dataclass
class Q:
    price: float = 124600
    change: float = 1100
    change_pct: float = 0.89
    ref_price: float = 123500
    ceiling: float = 132100
    floor: float = 114900
    timestamp: datetime = T0
    close: float | None = None

    @property
    def settled_price(self) -> float:
        return self.close if self.close is not None else self.price


@dataclass
class Out:
    episodes: int
    raw_win_rate: float | None
    win_prob: float = 0.6
    prob_low: float = 0.45
    prob_high: float = 0.74
    base_win_rate: float = 0.44
    median_return: float | None = 0.09
    p10_return: float | None = -0.09
    p90_return: float | None = 0.47
    avg_max_drawdown: float | None = -0.09


@dataclass
class A:
    entry_date: date
    returns: dict[int, float]


@dataclass
class Rep:
    outcomes: dict[int, Out]
    analogs: list[A]
    state: dict[str, str] = field(default_factory=lambda: {"trend": "below_both", "volume": "x"})
    matched_on: tuple[str, ...] = ("trend",)
    suggestion: str = "TRUNG_TINH"
    confidence: str = "trung_binh"
    as_of: date = date(2026, 11, 14)
    path: Any = None
    notes: list[str] = field(default_factory=list)


def test_quote_out_ratio_and_settled_price() -> None:
    q = quote_out(Q(close=125000))
    assert q is not None
    assert q["price"] == 125000 and q["change_ratio"] == pytest.approx(0.0089)
    assert quote_out(Q(price=0)) is None and quote_out(None) is None


def test_evidence_out_natural_frequency_episodes_and_labels() -> None:
    rep = Rep(
        outcomes={60: Out(11, 0.6364), 20: Out(12, None)},
        analogs=[A(date(2024, 3, 1), {60: 0.12, 20: 0.05}), A(date(2023, 1, 5), {20: -0.1})],
    )
    ev = evidence_out(rep)
    assert ev is not None
    by_h = {h["horizon"]: h for h in ev["horizons"]}
    assert by_h[60]["wins"] == 7 and by_h[20]["wins"] is None
    assert ev["episodes"] == [{"entry_date": date(2024, 3, 1), "ret": 0.12}]  # main horizon only
    state = {s["key"]: s for s in ev["state"]}
    assert state["trend"]["matched"] is True and state["volume"]["matched"] is False
    assert state["trend"]["label"] != "below_both"  # human label from FEATURE_LABELS
    assert state["volume"]["label"] == "x"  # unknown value falls back to the raw value


@dataclass
class Th:
    id: int
    plan_light: str | None
    plan_reasons: str | None = None
    title: str = "Kế hoạch"
    plan_summary: str | None = None
    actual_entry_price: float | None = None
    entry_price: float | None = 118000
    stop_loss: float | None = 108000
    target_price: float | None = 138000
    review_by: date | None = None
    plan_checked_at: datetime | None = None


def test_plan_out_worst_light_and_reasons() -> None:
    p = plan_out([Th(1, "xanh"), Th(2, "do", json.dumps(["Thủng mức sai"]))])
    assert p is not None and p["id"] == 2 and p["reasons"] == ["Thủng mức sai"]
    assert plan_out([Th(3, None, "not-json")])["reasons"] == []  # type: ignore[index]
    assert plan_out([]) is None


@dataclass
class Pos:
    qty: float
    avg_cost: float
    ticker: str = "FPT"


def test_position_out_weighted_cost_and_ratio() -> None:
    p = position_out([Pos(1000, 118000), Pos(1000, 120000)], 124600)
    assert p is not None
    assert p["qty"] == 2000 and p["avg_cost"] == 119000
    assert p["pnl"] == pytest.approx(124600 / 119000 - 1, abs=1e-6)
    assert position_out([], 1) is None


@dataclass
class D:
    id: int
    decision_type: str = "BUY"
    decision_at: datetime = T0
    price_at_decision: float | None = 118000
    quantity: int | None = 1000
    rationale: str = "Vào theo kế hoạch"
    outcome_verdict: str | None = None
    outcome_pnl_pct: float | None = 5.5


def test_journal_out_ratio() -> None:
    j = journal_out([D(1)])
    assert j[0]["pnl"] == pytest.approx(0.055) and j[0]["type"] == "BUY"


class FakeQuotes:
    async def get_quote(self, t: str) -> Q:
        raise RuntimeError("provider said: secret-token-123")


class FakeBaserate:
    async def analyze(self, t: str) -> Rep:
        return Rep(outcomes={60: Out(11, 0.6364)}, analogs=[])


@dataclass
class C:
    date: date
    close: float


class FakeOhlcv:
    async def get_latest_candles(self, t: str, n: int) -> list[C]:
        return [C(date(2026, 11, 13), 124000.0), C(date(2026, 11, 14), 124600.0)]


def broken_sessions() -> Any:
    raise RuntimeError("db down")


async def test_run_failing_panels_are_partial_and_position_falls_back_to_last_close() -> None:
    q = TickerScreenQuery(broken_sessions, FakeQuotes(), FakeBaserate(), FakeOhlcv())
    data, partial = await q.run("u", "fpt")
    assert partial == ["quote", "plan", "position", "journal", "watched"]
    assert data["ticker"] == "FPT"
    assert data["quote"] is None and data["plan"] is None and data["journal"] == []
    assert data["evidence"]["horizons"][0]["wins"] == 7
    assert [c["close"] for c in data["candles"]] == [124000.0, 124600.0]
    assert data["watched"] is False and data["stories"] == []
    assert "secret-token" not in repr(data)


class StoryBaserate:
    async def analyze(self, t: str) -> Rep:
        return Rep(outcomes={60: Out(2, 0.5)}, analogs=report().analogs)  # type: ignore[arg-type]


class OkQuotes:
    async def get_quote(self, t: str) -> Q:
        return Q()


async def test_ticker_stories_and_watched(engine: Any) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        s.add(WatchlistItem(user_id="u", ticker="FPT"))
        await s.commit()
    q = TickerScreenQuery(factory, OkQuotes(), StoryBaserate(), FakeOhlcv(), FakeStats())
    data, partial = await q.run("u", "fpt")
    assert partial == []
    assert data["watched"] is True
    assert [s["kind"] for s in data["stories"]] == ["calm"]
    other, _ = await q.run("u", "hpg")
    assert other["watched"] is False


async def test_ticker_stats_failure_keeps_screen(engine: Any) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    stats = FakeStats(fail=True)
    q = TickerScreenQuery(factory, OkQuotes(), StoryBaserate(), FakeOhlcv(), stats)
    data, partial = await q.run("u", "fpt")
    assert partial == ["stories"]
    assert data["quote"] is not None and data["evidence"] is not None
    assert data["stories"] == []
    assert "secret-token" not in repr(data)


class BrokenBaserate:
    async def analyze(self, t: str) -> Rep:
        raise RuntimeError("baserate down")


async def test_ticker_evidence_failure_has_no_stories(engine: Any) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    q = TickerScreenQuery(factory, OkQuotes(), BrokenBaserate(), FakeOhlcv(), FakeStats())
    data, partial = await q.run("u", "fpt")
    assert partial == ["evidence"]
    assert data["evidence"] is None and data["stories"] == []


async def test_ticker_slow_stories_time_out_as_partial(engine: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(ticker_screen, "STORIES_BUDGET_S", 0.05)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    q = TickerScreenQuery(factory, OkQuotes(), StoryBaserate(), FakeOhlcv(), SlowStats())
    with capture_logs() as logs:
        data, partial = await q.run("u", "fpt")
    assert partial == ["stories"]
    assert data["evidence"] is not None and data["stories"] == []
    assert {"panel": "stories", "error_type": "TimeoutError"}.items() <= logs[-1].items()
