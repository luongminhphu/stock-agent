"""PlansScreenQuery — one read for the /app "Kế hoạch" screen (GET /api/v2/screens/plans).

Owner: readmodel. Read-only; no AI (lessons are stored text from the replay loop).

Sections: open plans (stored after-close check), decision journal (+ lessons), and
"Kiểm chứng" — how past decisions turned out, as a natural frequency, next to the
accuracy ledger's own one-line conclusion (AccuracyProjection).

Panels (concurrent, one session each; failure → ``partial``, no exception text):
  plans · journal · accuracy · decision_stats

``decision_stats`` (PR 2G) runs only when the caller injects ``stats_service``
(``market.StatsService``): win rate of the owner's real closed trades as "x/n lệnh có lãi",
expectancy, losers vs winners holding time, and the same cash flows in VN-Index / E1VFVN30
(``readmodel.decision_stats``). Without it the key is absent from ``data``.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Coroutine
from typing import Any

from src.platform.logging import get_logger
from src.readmodel.board_screen import LIGHT_ORDER
from src.readmodel.decision_stats import DecisionStatsQuery, DecisionStatsSource
from src.readmodel.ticker_screen import journal_out, rules_out

logger = get_logger(__name__)

PANELS = ("plans", "journal", "accuracy")
DECISION_STATS_PANEL = "decision_stats"
JOURNAL_LIMIT = 50
ACCURACY_DAYS = 90


def plan_rows(theses: list[Any]) -> list[dict[str, Any]]:
    rows = []
    for t in theses:
        try:
            reasons = json.loads(t.plan_reasons) if t.plan_reasons else []
        except ValueError:
            reasons = []
        rows.append(
            {
                "id": t.id,
                "ticker": t.ticker.upper(),
                "title": t.title,
                "light": t.plan_light,
                "summary": t.plan_summary,
                "reasons": [str(r) for r in reasons] if isinstance(reasons, list) else [],
                "entry_price": t.actual_entry_price or t.entry_price,
                "stop_price": t.stop_loss,
                "target_price": t.target_price,
                "review_by": t.review_by,
                "checked_at": t.plan_checked_at,
                "invalidation_rules": rules_out(t),
                "invalidation": None,  # evaluated on the ticker screen only
            }
        )
    rows.sort(key=lambda r: (LIGHT_ORDER.get(r["light"] or "", 9), r["ticker"], r["id"]))
    return rows


def journal_rows(decisions: list[Any]) -> list[dict[str, Any]]:
    return [
        {**row, "ticker": d.ticker.upper(), "lesson": d.key_lesson}
        for d, row in zip(decisions, journal_out(decisions), strict=True)
    ]


def decision_tally(rows: list[dict[str, Any]]) -> dict[str, int]:
    """Natural frequency of evaluated decisions: how many turned out right / wrong / mixed."""
    evaluated = [r for r in rows if r["verdict"]]
    return {
        "evaluated": len(evaluated),
        "correct": sum(1 for r in evaluated if r["verdict"] == "CORRECT"),
        "incorrect": sum(1 for r in evaluated if r["verdict"] == "INCORRECT"),
        "mixed": sum(1 for r in evaluated if r["verdict"] == "MIXED"),
        "pending": len(rows) - len(evaluated),
    }


def accuracy_out(acc: dict[str, Any] | None) -> dict[str, Any] | None:
    if not acc:
        return None
    summary = acc.get("summary") or {}
    pre = (acc.get("by_source") or {}).get("pretrade") or {}
    return {
        "verdict": str(summary.get("verdict") or "empty"),
        "headline": str(summary.get("headline") or ""),
        "detail": str(summary.get("detail") or ""),
        "days": acc.get("days"),
        "pretrade_evaluated": pre.get("evaluated"),
        "pretrade_followed": pre.get("followed"),
        "pretrade_ignored": pre.get("ignored"),
    }


class PlansScreenQuery:
    def __init__(
        self,
        session_factory: Callable[[], Any],
        stats_service: DecisionStatsSource | None = None,
    ) -> None:
        self._sessions = session_factory
        self._stats_service = stats_service

    async def _plans(self, user_id: str) -> list[Any]:
        from sqlalchemy import select  # noqa: PLC0415

        from src.thesis.models import Thesis  # noqa: PLC0415
        from src.thesis.plan_service import OPEN_STATUSES  # noqa: PLC0415

        async with self._sessions() as session:
            stmt = select(Thesis).where(Thesis.user_id == user_id, Thesis.status.in_(OPEN_STATUSES))
            return list((await session.execute(stmt)).scalars().all())

    async def _journal(self, user_id: str) -> list[Any]:
        from sqlalchemy import select  # noqa: PLC0415

        from src.thesis.models import DecisionLog, DecisionType  # noqa: PLC0415

        async with self._sessions() as session:
            stmt = (
                select(DecisionLog)
                .where(
                    DecisionLog.user_id == user_id,
                    DecisionLog.decision_type != DecisionType.PRETRADE_ADVICE,
                )
                .order_by(DecisionLog.decision_at.desc(), DecisionLog.id.desc())
                .limit(JOURNAL_LIMIT)
            )
            return list((await session.execute(stmt)).scalars().all())

    async def _accuracy(self, user_id: str) -> Any:
        from src.readmodel.accuracy_projection import AccuracyProjection  # noqa: PLC0415

        async with self._sessions() as session:
            return await AccuracyProjection(session).get(user_id, days=ACCURACY_DAYS)

    async def _decision_stats(self, user_id: str, stats: DecisionStatsSource) -> dict[str, Any]:
        return await DecisionStatsQuery(self._sessions, stats).run(user_id)

    async def run(self, user_id: str) -> tuple[dict[str, Any], list[str]]:
        names = list(PANELS)
        tasks: list[Coroutine[Any, Any, Any]] = [
            self._plans(user_id),
            self._journal(user_id),
            self._accuracy(user_id),
        ]
        if self._stats_service is not None:
            names.append(DECISION_STATS_PANEL)
            tasks.append(self._decision_stats(user_id, self._stats_service))
        results = await asyncio.gather(*tasks, return_exceptions=True)
        partial: list[str] = []
        ok: dict[str, Any] = {}
        for name, res in zip(names, results, strict=True):
            if isinstance(res, BaseException):
                logger.warning(
                    "readmodel.plans_screen.panel_failed", panel=name, error_type=type(res).__name__
                )
                partial.append(name)
                ok[name] = None
            else:
                ok[name] = res
        journal = journal_rows(ok["journal"] or [])
        data = {
            "plans": plan_rows(ok["plans"] or []),
            "journal": journal,
            "tally": decision_tally(journal),
            "accuracy": accuracy_out(ok["accuracy"]),
        }
        if DECISION_STATS_PANEL in ok:
            data[DECISION_STATS_PANEL] = ok[DECISION_STATS_PANEL]
        return data, partial
