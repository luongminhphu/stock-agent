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
    assert data == {"indices": [], "mood": None, "heatmap": [], "catalysts": []}
