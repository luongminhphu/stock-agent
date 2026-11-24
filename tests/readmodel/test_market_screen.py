"""readmodel.market_screen — sector heatmap, mood, catalysts, partial panels."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from src.readmodel.market_screen import (
    MarketScreenQuery,
    catalysts_out,
    heatmap_groups,
    mood_out,
)


@dataclass
class Q:
    ticker: str
    price: float
    change_pct: float
    ceiling: float = 0
    floor: float = 0


SECTORS = {"FPT": "Technology", "CMG": "Technology", "VCB": "Banking", "HPG": "Materials"}


def test_heatmap_groups_sorted_worst_first_with_ratios() -> None:
    groups = heatmap_groups(
        [
            Q("fpt", 124600, 0.89),
            Q("CMG", 41000, -1.2),
            Q("VCB", 89100, -0.45),
            Q("HPG", 26900, 6.95, ceiling=26900),
            Q("XXX", 0, 0),
        ],
        lambda t: SECTORS.get(t, "Other"),
    )
    assert [g["sector"] for g in groups] == ["Banking", "Technology", "Materials"]
    tech = groups[1]
    assert [c["ticker"] for c in tech["cells"]] == ["CMG", "FPT"]
    assert tech["cells"][1]["change_ratio"] == pytest.approx(0.0089)
    assert groups[2]["cells"][0]["ceiling"] is True
    assert all(c["ticker"] != "XXX" for g in groups for c in g["cells"])


def test_mood_and_catalysts_shaping() -> None:
    assert mood_out({"market_bias": "BULLISH", "green_pct": 62.5})["green_ratio"] == 0.625  # type: ignore[index]
    assert mood_out({"bias": "x", "green_pct": "n/a"})["green_ratio"] is None  # type: ignore[index]
    assert mood_out(None) is None
    c = catalysts_out(
        [
            {
                "id": 1,
                "thesis_ticker": "fpt",
                "description": "ĐHCĐ",
                "expected_date": "2026-11-18T00:00:00",
                "days_until": 2,
            }
        ]
    )
    assert c[0]["ticker"] == "FPT" and c[0]["expected_date"] == "2026-11-18"


class Q2(MarketScreenQuery):
    async def _indices(self) -> Any:
        raise RuntimeError("secret-token-123")

    async def _mood(self, user_id: str) -> Any:
        return None

    async def _heatmap(self) -> Any:
        return []

    async def _catalysts(self, user_id: str) -> Any:
        return []


async def test_run_partial_without_exception_text() -> None:
    data, partial = await Q2(lambda: None, None, None).run("u")
    assert partial == ["indices"]
    assert data == {"indices": [], "mood": None, "heatmap": [], "catalysts": [], "stories": []}


class Q3(Q2):
    async def _indices(self) -> Any:
        return []


class FakeBaserate:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail, self.calls = fail, []  # type: ignore[var-annotated]

    async def analyze(self, t: str) -> Any:
        from tests.readmodel.test_stories_query import report

        self.calls.append(t)
        if self.fail:
            raise RuntimeError("secret-token-123")
        return report()


async def test_market_screen_stories() -> None:
    from tests.readmodel.test_stories_query import FakeStats

    br = FakeBaserate()
    data, partial = await Q3(
        lambda: None, None, None, baserate_service=br, stats_service=FakeStats()
    ).run("u")
    assert partial == [] and br.calls == ["VNINDEX"]
    assert data["stories"] and all(s["personal"] is False for s in data["stories"])
    assert "VN-Index" in data["stories"][0]["headline"]


@pytest.mark.parametrize("stats_fail,report_fail", [(True, False), (False, True)])
async def test_market_stories_failure_partial(stats_fail: bool, report_fail: bool) -> None:
    from tests.readmodel.test_stories_query import FakeStats

    data, partial = await Q3(
        lambda: None,
        None,
        None,
        baserate_service=FakeBaserate(fail=report_fail),
        stats_service=FakeStats(fail=stats_fail),
    ).run("u")
    assert partial == ["stories"] and data["stories"] == []
    assert "secret-token" not in repr(data)


async def test_market_no_services_no_stories() -> None:
    data, partial = await Q3(lambda: None, None, None).run("u")
    assert partial == [] and data["stories"] == []


async def test_market_slow_stories_time_out_as_partial(monkeypatch: Any) -> None:
    from structlog.testing import capture_logs

    from src.readmodel import market_screen
    from tests.readmodel.test_stories_query import SlowStats

    monkeypatch.setattr(market_screen, "STORIES_BUDGET_S", 0.05)
    q = Q3(lambda: None, None, None, baserate_service=FakeBaserate(), stats_service=SlowStats())
    with capture_logs() as logs:
        data, partial = await q.run("u")
    assert partial == ["stories"] and data["stories"] == []
    assert {"panel": "stories", "error_type": "TimeoutError"}.items() <= logs[-1].items()
