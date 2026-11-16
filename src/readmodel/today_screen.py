"""TodayScreenQuery — one read for the /app "Hôm nay" screen (GET /api/v2/screens/today).

Owner: readmodel. Read-only; never calls AI (the brief is the stored snapshot).

The day has three phases (plan §3.4): morning (brief → attention → plans),
session (attention + plans to watch), end of day (EOD brief → plan lights → today's
decisions). The phase defaults from ICT time; the user can switch.

Panels (concurrent, one session each; a failing panel → ``partial``):
  brief      — latest stored brief for the phase (morning for morning/session, eod for eod)
  attention  — AttentionService items (alerts, overdue reviews, catalysts)
  plans      — stored plan lights of open plans, worst first
  decisions  — decisions recorded today (pre-trade advice excluded)
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from typing import Any

from src.platform.logging import get_logger
from src.readmodel.board_screen import LIGHT_ORDER, open_plan_lights, pick_plan
from src.readmodel.ticker_screen import journal_out

logger = get_logger(__name__)

PHASES = ("morning", "session", "eod")
PANELS = ("brief", "attention", "plans", "decisions")
ICT = timedelta(hours=7)
SESSION_OPEN = time(9, 0)
SESSION_CLOSE = time(15, 0)


def default_phase(now_utc: datetime) -> str:
    local = (now_utc.astimezone(UTC) + ICT).replace(tzinfo=None)
    if local.weekday() >= 5:
        return "eod"  # weekend: look back at the last session
    if local.time() < SESSION_OPEN:
        return "morning"
    if local.time() < SESSION_CLOSE:
        return "session"
    return "eod"


def brief_phase(phase: str) -> str:
    return "eod" if phase == "eod" else "morning"


def _strs(v: Any) -> list[str]:
    if not isinstance(v, list):
        return []
    return [str(x) for x in v if x not in (None, "")]


def brief_out(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """Stored AI brief → display fields. Text stays text; the frontend labels it as AI."""
    if not raw:
        return None
    created = raw.get("created_at")
    if isinstance(created, str):
        try:
            created = datetime.fromisoformat(created)
        except ValueError:
            created = None
    return {
        "id": raw.get("id"),
        "phase": raw.get("phase"),
        "created_at": created,
        "headline": str(raw.get("headline") or ""),
        "summary": str(raw.get("summary") or ""),
        "sentiment": str(raw.get("sentiment") or ""),
        "key_movers": _strs(raw.get("key_movers")),
        "watchlist_alerts": _strs(raw.get("watchlist_alerts")),
        "action_items": _strs(raw.get("action_items")),
    }


def attention_out(resp: Any) -> list[dict[str, Any]]:
    items = getattr(resp, "items", None) or []
    return [
        {
            "kind": i.kind,
            "ticker": i.ticker.upper(),
            "message": i.message,
            "urgency": i.urgency,
            "at": i.ts,
        }
        for i in items
    ]


def plans_out(lights: dict[str, list[Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ticker, plans in lights.items():
        p = pick_plan(plans)
        if p is None:
            continue
        rows.append(
            {
                "ticker": ticker,
                "id": p.id,
                "light": p.light,
                "summary": p.summary,
                "checked_at": p.checked_at,
            }
        )
    rows.sort(key=lambda r: (LIGHT_ORDER.get(r["light"] or "", 9), r["ticker"]))
    return rows


def ict_day_start(now_utc: datetime) -> datetime:
    local = now_utc.astimezone(UTC) + ICT
    return datetime.combine(local.date(), time(0), tzinfo=UTC) - ICT


class TodayScreenQuery:
    def __init__(self, session_factory: Callable[[], Any]) -> None:
        self._sessions = session_factory

    async def _brief(self, user_id: str, phase: str) -> Any:
        from src.readmodel.dashboard_service import DashboardService  # noqa: PLC0415

        async with self._sessions() as session:
            return await DashboardService(session).get_brief_latest(user_id, brief_phase(phase))

    async def _attention(self, user_id: str) -> Any:
        from src.readmodel.attention_service import AttentionService  # noqa: PLC0415

        async with self._sessions() as session:
            return await AttentionService(session).get_attention_needed(user_id=user_id, limit=10)

    async def _plans(self, user_id: str) -> Any:
        async with self._sessions() as session:
            return await open_plan_lights(session, user_id)

    async def _decisions(self, user_id: str, since: datetime) -> list[Any]:
        from sqlalchemy import select  # noqa: PLC0415

        from src.thesis.models import DecisionLog, DecisionType  # noqa: PLC0415

        async with self._sessions() as session:
            stmt = (
                select(DecisionLog)
                .where(
                    DecisionLog.user_id == user_id,
                    DecisionLog.decision_at >= since,
                    DecisionLog.decision_type != DecisionType.PRETRADE_ADVICE,
                )
                .order_by(DecisionLog.decision_at.desc(), DecisionLog.id.desc())
                .limit(50)
            )
            return list((await session.execute(stmt)).scalars().all())

    async def run(
        self, user_id: str, phase: str, now_utc: datetime
    ) -> tuple[dict[str, Any], list[str]]:
        results = await asyncio.gather(
            self._brief(user_id, phase),
            self._attention(user_id),
            self._plans(user_id),
            self._decisions(user_id, ict_day_start(now_utc)),
            return_exceptions=True,
        )
        partial: list[str] = []
        ok: dict[str, Any] = {}
        for name, res in zip(PANELS, results, strict=True):
            if isinstance(res, BaseException):
                logger.warning(
                    "readmodel.today_screen.panel_failed", panel=name, error_type=type(res).__name__
                )
                partial.append(name)
                ok[name] = None
            else:
                ok[name] = res
        decisions = []
        for d, row in zip(ok["decisions"] or [], journal_out(ok["decisions"] or []), strict=True):
            decisions.append({**row, "ticker": d.ticker.upper()})
        data = {
            "phase": phase,
            "brief": brief_out(ok["brief"]),
            "attention": attention_out(ok["attention"]),
            "plans": plans_out(ok["plans"] or {}),
            "decisions": decisions,
        }
        return data, partial
