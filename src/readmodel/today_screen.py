"""TodayScreenQuery — one read for the /app "Hôm nay" screen (GET /api/v2/screens/today).

Owner: readmodel. Read-only; never calls AI (the brief is the stored snapshot).

The day has three phases (plan §3.4): morning (brief → attention → plans),
session (attention + plans to watch), end of day (EOD brief → plan lights → today's
decisions). The phase defaults from ICT time; the user can switch.

Panels (concurrent, one session each; a failing panel → ``partial``):
  brief      — latest stored brief for the phase (morning for morning/session, eod for eod).
               Since PR 2F a brief names only metrics at an extreme percentile of their own
               history (``BriefOutput.extremes``: deterministic lines). The snapshot stores the
               lines as text, so ``extreme_out`` reads them back into fields (metric, value,
               side, n, period); a line it cannot read keeps only ``line``. The legacy market
               ``sentiment`` label is returned only for pre-2F snapshots (``format="legacy"``).
  attention  — AttentionService items (alerts, overdue reviews, catalysts)
  plans      — stored plan lights of open plans, worst first
  decisions  — decisions recorded today (pre-trade advice excluded)
"""

from __future__ import annotations

import asyncio
import re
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


# ``briefing.extremes.extreme_line``: "<metric> <value>: <frequency> (≤P5|≥P95)."
_EXTREME_LINE = re.compile(
    r"^(?P<metric>.+?) (?P<value>[+−-]?\d+(?:,\d+)?(?:%| lần)): (?P<freq>.+) "
    r"\((?P<band>≤P5|≥P95)\)\.$"
)
_EXTREME_SPAN = re.compile(
    r"(?:trong |/)(?P<n>\d[\d.]*) phiên (?P<period>từ \d{2}/\d{4} đến \d{2}/\d{4})"
)
_TICKER = re.compile(r"^[A-Z0-9]{1,10}$")
_MARKET_LABEL = "VN-Index"


def extreme_out(line: str) -> dict[str, Any]:
    """One stored extremes line → fields for the UI. Unreadable parts come back None."""
    out: dict[str, Any] = {
        "line": line,
        "ticker": None,
        "metric": None,
        "value": None,
        "side": None,
        "band": None,
        "frequency": None,
        "n": None,
        "period": None,
    }
    m = _EXTREME_LINE.match(line.strip())
    if m is None:
        return out
    metric = m["metric"]
    first = metric.split(" ", 1)[0]
    ticker = "VNINDEX" if first == _MARKET_LABEL else first if _TICKER.match(first) else None
    out.update(
        ticker=ticker,
        metric=metric,
        value=m["value"],
        side="low" if m["band"] == "≤P5" else "high",
        band=m["band"],
        frequency=m["freq"],
    )
    span = _EXTREME_SPAN.search(m["freq"])
    if span is not None:
        out.update(n=int(span["n"].replace(".", "")), period=span["period"])
    return out


def is_extremes_brief(raw: dict[str, Any]) -> bool:
    """True for briefs built since PR 2F (extremes only, no market lean)."""
    return "extremes" in raw or "summary_source" in raw


def brief_out(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """Stored brief → display fields. Text stays text; the frontend labels AI text as AI.

    ``format`` is ``"extremes"`` for briefs built since PR 2F (the snapshot has ``extremes``
    / ``summary_source``) and ``"legacy"`` before. ``sentiment`` is None for new briefs: the
    brief no longer has a market lean, and the UI must not render one.
    """
    if not raw:
        return None
    is_new = is_extremes_brief(raw)
    lines = _strs(raw.get("extremes"))
    source = raw.get("summary_source")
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
        "format": "extremes" if is_new else "legacy",
        "summary_source": source if source in ("ai", "rules") else None,
        "extremes": [extreme_out(x) for x in lines],
        "sentiment": None if is_new else (str(raw.get("sentiment") or "") or None),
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
