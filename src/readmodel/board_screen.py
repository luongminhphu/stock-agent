"""BoardScreenQuery — one read for the /app "Danh mục" screen (GET /api/v2/screens/board).

Owner: readmodel. Read-only; no AI, no market adapters.

Combines, per ticker:
  * the position board (readmodel.position_board — same rows as /api/v1/board),
  * the natural frequency behind each probability (wins / episodes, MASTER §1.1),
  * the stored plan light of the user's open plans (thesis.plan_light, written after the
    close by PlanCheckService — this screen never re-evaluates plans).

Panels run concurrently, each with its own session (no shared AsyncSession):
  * ``board`` is the core panel — if it fails the request fails.
  * ``plans`` is optional — on failure the rows come back without a plan and
    ``partial`` lists "plans". Missing quotes are reported as "quotes".
  * ``stories`` (only with an injected ``stats_service``) — precedent stories per row
    (readmodel.stories_query); a failing row gets ``[]`` and ``partial`` lists "stories".

v2 numbers: every ratio is a fraction (0.0533 = +5.33%); /api/v1/board keeps percents.
Row errors never carry exception text (``evidence_error`` is a flag).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from src.platform.logging import get_logger
from src.readmodel.position_board import (
    MAIN_HORIZON,
    BoardInputs,
    BoardRow,
    PositionBoardService,
    build_rows,
    summarize,
)
from src.readmodel.stories_query import StoryLoader, buy_dates

logger = get_logger(__name__)

# Optional stories step: a slow fundamentals source must not hold up the landing screen.
STORIES_BUDGET_S = 6.0

# Worst first: a ticker with several open plans shows its most urgent light.
LIGHT_ORDER = {"do": 0, "vang": 1, "xanh": 2, "xam": 3}


@dataclass(frozen=True)
class PlanLight:
    id: int
    light: str | None  # xanh | vang | do | xam | None (not checked yet)
    summary: str | None
    checked_at: datetime | None
    stop_price: float | None
    target_price: float | None


def natural_wins(report: Any, horizon: int = MAIN_HORIZON) -> int | None:
    """Episodes with a profit, as used by the base-rate posterior: round(raw_rate · n)."""
    if report is None:
        return None
    o = report.outcomes.get(horizon)
    if o is None or o.raw_win_rate is None or not o.episodes:
        return None
    return round(o.raw_win_rate * o.episodes)


def pick_plan(plans: list[PlanLight]) -> PlanLight | None:
    if not plans:
        return None
    return min(plans, key=lambda p: (LIGHT_ORDER.get(p.light or "", 9), p.id))


def _ratio(pct: float | None) -> float | None:
    return None if pct is None else round(pct / 100, 6)


def screen_row(
    row: BoardRow,
    wins: int | None,
    plan: PlanLight | None,
    stories: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "ticker": row.ticker,
        "held": row.in_portfolio,
        "watched": row.in_watchlist,
        "qty": row.qty,
        "avg_cost": row.avg_cost,
        "price": row.price,
        "market_value": row.market_value,
        "weight": _ratio(row.weight),
        "pnl": _ratio(row.pnl_pct),
        "evidence": {
            "episodes": row.episodes,
            "wins": wins,
            "win_prob": row.win_prob,
            "base_win": row.base_win,
            "edge": row.edge,
            "median": row.median,
            "p10": row.p10,
            "p90": row.p90,
            "typical_drawdown": row.typical_drawdown,
            "confidence": row.confidence,
            "suggestion": row.suggestion,
        },
        "drawdown_flag": row.drawdown_flag,
        "state": row.state,
        "plan": None
        if plan is None
        else {
            "id": plan.id,
            "light": plan.light,
            "summary": plan.summary,
            "checked_at": plan.checked_at,
            "stop_price": plan.stop_price,
            "target_price": plan.target_price,
        },
        "evidence_error": row.error is not None,
        "stories": stories or [],
    }


def screen_summary(rows: list[BoardRow], out_rows: list[dict[str, Any]]) -> dict[str, Any]:
    base = summarize(rows)
    held = [r for r in out_rows if r["held"]]
    lights = {"xanh": 0, "vang": 0, "do": 0, "none": 0}
    for r in held:
        light = (r["plan"] or {}).get("light")
        lights[light if light in ("xanh", "vang", "do") else "none"] += 1
    counted = [r["evidence"] for r in held if r["evidence"]["wins"] is not None]
    return {
        "holdings": base["holdings"],
        "watchlist_only": base["watchlist_only"],
        "portfolio_value": base["portfolio_value"],
        "weighted_win_prob": base["weighted_win_prob"],
        # natural frequency behind the weighted probability (MASTER §1.1)
        "holdings_wins": sum(e["wins"] for e in counted) if counted else None,
        "holdings_episodes": sum(e["episodes"] for e in counted) if counted else None,
        "plan_lights": lights,
        "abnormal_drawdowns": base["abnormal_drawdowns"],
        "insufficient": base["insufficient"],
    }


async def open_plan_lights(session: Any, user_id: str) -> dict[str, list[PlanLight]]:
    from sqlalchemy import select  # noqa: PLC0415

    from src.thesis.models import Thesis  # noqa: PLC0415
    from src.thesis.plan_service import OPEN_STATUSES  # noqa: PLC0415

    stmt = select(
        Thesis.id,
        Thesis.ticker,
        Thesis.plan_light,
        Thesis.plan_summary,
        Thesis.plan_checked_at,
        Thesis.stop_loss,
        Thesis.target_price,
    ).where(Thesis.user_id == user_id, Thesis.status.in_(OPEN_STATUSES))
    out: dict[str, list[PlanLight]] = {}
    for r in (await session.execute(stmt)).all():
        out.setdefault(r.ticker.upper(), []).append(
            PlanLight(
                r.id, r.plan_light, r.plan_summary, r.plan_checked_at, r.stop_loss, r.target_price
            )
        )
    return out


class BoardScreenQuery:
    def __init__(
        self,
        session_factory: Callable[[], Any],
        quote_service: Any,
        baserate_service: Any,
        stats_service: Any | None = None,
    ) -> None:
        self._sessions = session_factory
        self._quotes = quote_service
        self._baserate = baserate_service
        self._stats = stats_service

    async def _board(self, user_id: str) -> BoardInputs:
        async with self._sessions() as session:
            return await PositionBoardService(session, self._quotes, self._baserate).collect(
                user_id
            )

    async def _plans(self, user_id: str) -> dict[str, list[PlanLight]]:
        async with self._sessions() as session:
            return await open_plan_lights(session, user_id)

    async def _stories(
        self, user_id: str, rows: list[BoardRow], reports: dict[str, Any], partial: list[str]
    ) -> dict[str, list[dict[str, Any]]]:
        """Stories per ticker; any failure leaves that ticker (or all) with ``[]``."""
        # A row without precedent evidence would wrongly read "no history": no stories for it.
        rows = [r for r in rows if r.error is None]
        loader = StoryLoader(self._stats)
        failures: list[BaseException] = []
        out: dict[str, list[dict[str, Any]]] = {}

        async def collect() -> list[Any]:
            async with self._sessions() as session:
                buys = await buy_dates(session, user_id)
            chases = await loader.user_chases(buys)
            return await asyncio.gather(
                *(
                    loader.stories(
                        r.ticker,
                        reports.get(r.ticker),
                        held=r.in_portfolio,
                        pnl=_ratio(r.pnl_pct),
                        typical_drawdown=r.typical_drawdown,
                        position_value=r.market_value if r.in_portfolio else None,
                        chases=chases,
                    )
                    for r in rows
                ),
                return_exceptions=True,
            )

        try:
            results = await asyncio.wait_for(collect(), STORIES_BUDGET_S)
            for r, res in zip(rows, results, strict=True):
                if isinstance(res, BaseException):
                    failures.append(res)
                else:
                    out[r.ticker] = res
        except Exception as exc:  # noqa: BLE001 — optional panel, never fails the screen
            failures.append(exc)
        if failures:
            logger.warning(
                "readmodel.board_screen.panel_failed",
                panel="stories",
                error_type=type(failures[0]).__name__,
            )
            partial.append("stories")
        return out

    async def run(self, user_id: str, today: date) -> tuple[dict[str, Any], list[str]]:
        results = await asyncio.gather(
            self._board(user_id), self._plans(user_id), return_exceptions=True
        )
        board_res = results[0]
        plans_res = results[1]
        if isinstance(board_res, BaseException):
            raise board_res
        partial: list[str] = []
        plans: dict[str, list[PlanLight]] = {}
        if isinstance(plans_res, BaseException):
            logger.warning(
                "readmodel.board_screen.plans_failed", error_type=type(plans_res).__name__
            )
            partial.append("plans")
        else:
            plans = plans_res
        if not board_res.quotes_ok:
            partial.append("quotes")
        i = board_res
        rows = build_rows(i.positions, i.watchlist, i.prices, i.reports, i.errors)
        stories = await self._stories(user_id, rows, i.reports, partial) if self._stats else {}
        out_rows = [
            screen_row(
                r,
                natural_wins(i.reports.get(r.ticker)),
                pick_plan(plans.get(r.ticker, [])),
                stories.get(r.ticker),
            )
            for r in rows
        ]
        return {"summary": screen_summary(rows, out_rows), "rows": out_rows}, partial
