"""readmodel.plans_screen — plan ordering, journal + lessons, decision tally, accuracy."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from src.readmodel.plans_screen import (
    PlansScreenQuery,
    accuracy_out,
    decision_tally,
    journal_rows,
    plan_rows,
)


@dataclass
class Th:
    id: int
    ticker: str
    plan_light: str | None
    plan_reasons: str | None = None
    title: str = "Kế hoạch"
    plan_summary: str | None = None
    actual_entry_price: float | None = None
    entry_price: float | None = 100.0
    stop_loss: float | None = 90.0
    target_price: float | None = 130.0
    review_by: Any = None
    plan_checked_at: Any = None


def test_plan_rows_worst_light_first() -> None:
    rows = plan_rows(
        [
            Th(1, "fpt", "xanh"),
            Th(2, "hpg", "do", json.dumps(["Thủng mức sai"])),
            Th(3, "vnm", None),
        ]
    )
    assert [r["ticker"] for r in rows] == ["HPG", "FPT", "VNM"]
    assert rows[0]["reasons"] == ["Thủng mức sai"]


@dataclass
class D:
    id: int
    ticker: str
    outcome_verdict: str | None
    key_lesson: str | None = None
    decision_type: str = "BUY"
    decision_at: datetime = datetime(2026, 11, 1, tzinfo=UTC)
    price_at_decision: float | None = 100.0
    quantity: int | None = 100
    rationale: str = "lý do"
    outcome_pnl_pct: float | None = None


def test_journal_and_tally() -> None:
    rows = journal_rows(
        [
            D(1, "fpt", "CORRECT", "Đừng mua đuổi"),
            D(2, "hpg", "INCORRECT"),
            D(3, "vnm", None),
            D(4, "fpt", "CORRECT"),
        ]
    )
    assert rows[0]["ticker"] == "FPT" and rows[0]["lesson"] == "Đừng mua đuổi"
    assert decision_tally(rows) == {
        "evaluated": 3,
        "correct": 2,
        "incorrect": 1,
        "mixed": 0,
        "pending": 1,
    }


def test_accuracy_out() -> None:
    out = accuracy_out(
        {
            "days": 90,
            "summary": {"verdict": "insufficient", "headline": "Chưa đủ dữ liệu", "detail": "…"},
            "by_source": {"pretrade": {"evaluated": 2, "followed": 1, "ignored": 1}},
        }
    )
    assert out == {
        "verdict": "insufficient",
        "headline": "Chưa đủ dữ liệu",
        "detail": "…",
        "days": 90,
        "pretrade_evaluated": 2,
        "pretrade_followed": 1,
        "pretrade_ignored": 1,
    }
    assert accuracy_out(None) is None


class Q(PlansScreenQuery):
    async def _plans(self, user_id: str) -> list[Any]:
        return [Th(1, "fpt", "vang")]

    async def _journal(self, user_id: str) -> list[Any]:
        raise RuntimeError("secret-token-123")

    async def _accuracy(self, user_id: str) -> Any:
        return None


async def test_run_partial() -> None:
    data, partial = await Q(lambda: None).run("u")
    assert partial == ["journal"]
    assert data["tally"]["evaluated"] == 0 and data["plans"][0]["light"] == "vang"
    assert "secret-token" not in repr(data)
