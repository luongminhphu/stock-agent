"""readmodel.derivatives_screen — book shaping, marks, partial panels."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from src.readmodel.derivatives_screen import (
    DerivativesScreenQuery,
    basis_out,
    book_row,
    marks_from,
)

SNAP = {
    "as_of": date(2026, 11, 16),
    "vn30": 1352.1,
    "contracts": [
        {
            "series": "F1M",
            "code": "VN30F2611",
            "krx": "41I1GB000",
            "expiry": date(2026, 11, 19),
            "days_to_expiry": 3,
            "price": 1349.8,
            "basis": -2.3,
        },
        {
            "series": "F2M",
            "code": "VN30F2612",
            "krx": "41I1GC000",
            "expiry": date(2026, 12, 17),
            "days_to_expiry": 31,
            "price": None,
            "basis": None,
        },
    ],
}


def test_marks_by_code_and_krx_symbol() -> None:
    assert marks_from(SNAP) == {"VN30F2611": 1349.8, "41I1GB000": 1349.8}
    assert marks_from(None) == {}


def test_book_row_ratio_and_flags() -> None:
    r = book_row(
        {
            "id": 1,
            "contract_code": "VN30F2611",
            "side": "short",
            "qty": 2,
            "entry_price": 1360.0,
            "mark_price": 1349.8,
            "unrealized_pnl": 2_040_000,
            "initial_margin": 50_000_000,
            "pnl_on_margin_pct": 4.08,
            "days_to_expiry": 3,
            "roll_warning": True,
            "purpose": "hedge",
        }
    )
    assert (
        r["side"] == "SHORT"
        and r["pnl_on_margin"] == pytest.approx(0.0408)
        and r["roll_warning"] is True
    )


class FakeDeriv:
    async def contracts(self, today: date) -> dict[str, Any]:
        return SNAP

    async def basis_history(self, today: date, days: int) -> Any:
        raise RuntimeError("secret-token-123")

    async def vn30_baserate(self) -> Any:
        raise RuntimeError("secret-token-123")


class Q(DerivativesScreenQuery):
    async def _book(self, user_id: str) -> Any:
        raise RuntimeError("db down")

    async def _stock_positions(self, user_id: str) -> list[Any]:
        return []


async def test_run_partial_panels_and_no_hedge_without_positions() -> None:
    data, partial = await Q(lambda: None, None, FakeDeriv()).run("u", date(2026, 11, 16))
    assert partial == ["basis", "vn30", "book"]
    assert [c["series"] for c in data["contracts"]] == ["F1M", "F2M"]
    assert data["vn30"] == 1352.1 and data["hedge"] is None and data["book"] == []
    assert "secret-token" not in repr(data)


def test_basis_percentile_becomes_a_fraction() -> None:
    class St:
        current, samples, median, p10, p90, percentile_of_current = (
            -2.3,
            144,
            -6.18,
            -11.05,
            -1.68,
            83.3,
        )

    assert basis_out(St())["percentile_of_current"] == pytest.approx(0.833)  # type: ignore[index]
    assert basis_out(None) is None


class _Basis:
    current, samples, median, p10, p90, percentile_of_current = (
        -9.4,
        144,
        -6.18,
        -11.05,
        -1.68,
        95.0,
    )


class StoryDeriv(FakeDeriv):
    def __init__(self, *, vn30_fail: bool = False) -> None:
        self.vn30_fail = vn30_fail

    async def basis_history(self, today: date, days: int) -> Any:
        return _Basis()

    async def vn30_baserate(self) -> Any:
        from tests.readmodel.test_board_screen import BoardReport
        from tests.readmodel.test_stories_query import report

        if self.vn30_fail:
            raise RuntimeError("secret-token-123")
        rep = BoardReport(report().analogs)
        rep.path, rep.as_of, rep.notes = None, date(2026, 11, 14), []  # type: ignore[attr-defined]
        return rep


class QOk(Q):
    async def _book(self, user_id: str) -> Any:
        return None, []


async def test_derivatives_basis_story_at_extreme() -> None:
    from tests.readmodel.test_stories_query import FakeStats

    data, partial = await QOk(lambda: None, None, StoryDeriv(), FakeStats()).run(
        "u", date(2026, 11, 16)
    )
    assert partial == []
    basis = [s for s in data["stories"] if s["kind"] == "basis"]
    assert basis and basis[0]["numbers"]["percentile"] == pytest.approx(0.95)
    assert "VN30" in basis[0]["headline"]


async def test_derivatives_no_stats_service_empty_stories() -> None:
    data, partial = await QOk(lambda: None, None, StoryDeriv()).run("u", date(2026, 11, 16))
    assert partial == [] and data["stories"] == []


async def test_derivatives_no_stories_when_vn30_failed() -> None:
    from tests.readmodel.test_stories_query import FakeStats

    data, partial = await QOk(lambda: None, None, StoryDeriv(vn30_fail=True), FakeStats()).run(
        "u", date(2026, 11, 16)
    )
    assert partial == ["vn30"] and data["stories"] == []


async def test_derivatives_stories_failure_partial() -> None:
    from tests.readmodel.test_stories_query import FakeStats

    data, partial = await QOk(lambda: None, None, StoryDeriv(), FakeStats(fail=True)).run(
        "u", date(2026, 11, 16)
    )
    assert partial == ["stories"] and data["stories"] == []
    assert "secret-token" not in repr(data)


async def test_derivatives_slow_stories_time_out_as_partial(monkeypatch: Any) -> None:
    from structlog.testing import capture_logs

    from src.readmodel import derivatives_screen
    from tests.readmodel.test_stories_query import SlowStats

    monkeypatch.setattr(derivatives_screen, "STORIES_BUDGET_S", 0.05)
    q = QOk(lambda: None, None, StoryDeriv(), SlowStats())
    with capture_logs() as logs:
        data, partial = await q.run("u", date(2026, 11, 16))
    assert partial == ["stories"] and data["stories"] == []
    assert {"panel": "stories", "error_type": "TimeoutError"}.items() <= logs[-1].items()
