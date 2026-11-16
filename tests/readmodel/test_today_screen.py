"""readmodel.today_screen — phase by ICT time, brief shaping, plan ordering, partial panels."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from src.readmodel.board_screen import PlanLight
from src.readmodel.today_screen import (
    TodayScreenQuery,
    brief_out,
    default_phase,
    ict_day_start,
    plans_out,
)


def utc(h: int, m: int = 0, day: int = 16) -> datetime:
    return datetime(2026, 11, day, h, m, tzinfo=UTC)  # 2026-11-16 is a Monday


def test_default_phase_follows_ict_session() -> None:
    assert default_phase(utc(1, 59)) == "morning"  # 08:59 ICT
    assert default_phase(utc(2, 0)) == "session"  # 09:00 ICT
    assert default_phase(utc(7, 59)) == "session"  # 14:59 ICT
    assert default_phase(utc(8, 0)) == "eod"  # 15:00 ICT
    assert default_phase(utc(18, 0, day=15)) == "morning"  # Mon 01:00 ICT
    assert default_phase(utc(3, 0, day=15)) == "eod"  # Sunday


def test_ict_day_start() -> None:
    assert ict_day_start(utc(1, 0)) == datetime(2026, 11, 15, 17, 0, tzinfo=UTC)


def test_brief_out_coerces_ai_payload() -> None:
    b = brief_out(
        {
            "id": 7,
            "phase": "morning",
            "created_at": "2026-11-16T00:30:00+00:00",
            "headline": "Thị trường chờ",
            "summary": "…",
            "key_movers": ["FPT", None, 3],
            "action_items": "not a list",
        }
    )
    assert b is not None
    assert b["key_movers"] == ["FPT", "3"] and b["action_items"] == []
    assert b["created_at"].hour == 0
    assert brief_out(None) is None and brief_out({}) is None


def test_plans_out_worst_first() -> None:
    rows = plans_out(
        {
            "FPT": [PlanLight(1, "xanh", "ok", None, None, None)],
            "HPG": [PlanLight(2, "do", "thủng mức sai", None, None, None)],
            "VNM": [PlanLight(3, "vang", "gần mức sai", None, None, None)],
        }
    )
    assert [r["ticker"] for r in rows] == ["HPG", "VNM", "FPT"]


class Q(TodayScreenQuery):
    async def _brief(self, user_id: str, phase: str) -> Any:
        raise RuntimeError("secret-token-123")

    async def _attention(self, user_id: str) -> Any:
        @dataclass
        class Item:
            kind: str = "overdue_review"
            ticker: str = "fpt"
            message: str = "Chưa xem lại 21 ngày"
            urgency: str = "high"
            ts: datetime = utc(1)

        @dataclass
        class Resp:
            items: list[Any]

        return Resp([Item()])

    async def _plans(self, user_id: str) -> Any:
        return {}

    async def _decisions(self, user_id: str, since: datetime) -> list[Any]:
        return []


async def test_run_brief_failure_is_partial() -> None:
    data, partial = await Q(lambda: None).run("u", "morning", utc(1))
    assert partial == ["brief"]
    assert data["brief"] is None and data["phase"] == "morning"
    assert data["attention"][0]["ticker"] == "FPT"
    assert "secret-token" not in repr(data)
