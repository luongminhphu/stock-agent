"""TickerScreenQuery — one read for the /app ticker screen (GET /api/v2/screens/ticker/{t}).

Owner: readmodel. Read-only; no AI, no market adapters (services are passed in).

Panels (run concurrently; DB panels open their own session):
  quote     — live/closing quote (QuoteService)
  evidence  — precedents of the ticker's current state (BaseRateService.analyze):
              natural frequency per horizon, shrunk probability, base rate, 10–90%
              range, the main-horizon (60-session) return of every episode, path to Stop/Target
  candles   — last 120 daily closes (OHLCVService)
  plan      — the user's open plan for the ticker (stored after-close check, worst light),
              with its stored quantitative invalidation rules (``invalidation_rules``). When the
              caller injects ``stats_service`` the rules are also evaluated for today through
              ``thesis.invalidation_rules.InvalidationRuleService`` (``plan.invalidation``;
              a failure there is reported as partial ``invalidation``). Belief templates of
              a plan without stored rules are not evaluated here.
  position  — open position (qty, cost, P&L)
  journal   — last 10 decisions on the ticker (pre-trade advice rows excluded)
  watched   — whether the ticker is on the user's watchlist (failure → False)
  stories   — precedent stories (readmodel.stories_query), only with an injected
              ``stats_service``; failure → ``[]`` and partial ``stories``

A failing panel is listed in ``partial`` and comes back as null/empty; nothing here
carries exception text. Ratios are fractions (v2).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

from src.market.baserate import FEATURE_LABELS
from src.platform.logging import get_logger
from src.readmodel.board_screen import LIGHT_ORDER
from src.readmodel.position_board import MAIN_HORIZON
from src.readmodel.stories_query import StoryLoader, buy_dates
from src.thesis.invalidation_rules import InvalidationRuleService, RuleCheck, stored_rules

logger = get_logger(__name__)

# Optional stories step: a slow fundamentals source must not hold up the screen.
STORIES_BUDGET_S = 8.0

CANDLES = 120
JOURNAL_LIMIT = 10
PANELS = ("quote", "evidence", "candles", "plan", "position", "journal", "watched")


def quote_out(q: Any) -> dict[str, Any] | None:
    if q is None or not q.price:
        return None
    return {
        "price": float(q.settled_price),
        "change": float(q.change),
        "change_ratio": round(float(q.change_pct) / 100, 6),
        "ref": float(q.ref_price),
        "ceiling": float(q.ceiling),
        "floor": float(q.floor),
        "at": q.timestamp,
    }


def evidence_out(rep: Any) -> dict[str, Any] | None:
    if rep is None:
        return None
    horizons = []
    for h in sorted(rep.outcomes):
        o = rep.outcomes[h]
        wins = (
            round(o.raw_win_rate * o.episodes)
            if o.raw_win_rate is not None and o.episodes
            else None
        )
        horizons.append(
            {
                "horizon": h,
                "episodes": o.episodes,
                "wins": wins,
                "win_prob": o.win_prob,
                "prob_low": o.prob_low,
                "prob_high": o.prob_high,
                "base_win": o.base_win_rate,
                "median": o.median_return,
                "p10": o.p10_return,
                "p90": o.p90_return,
                "typical_drawdown": o.avg_max_drawdown,
            }
        )
    episodes = [
        {"entry_date": a.entry_date, "ret": a.returns[MAIN_HORIZON]}
        for a in rep.analogs
        if a.returns.get(MAIN_HORIZON) is not None
    ]
    path = rep.path
    return {
        "as_of": rep.as_of,
        "state": [
            {
                "key": k,
                "label": FEATURE_LABELS.get(k, {}).get(v, v),
                "matched": k in rep.matched_on,
            }
            for k, v in rep.state.items()
        ],
        "suggestion": rep.suggestion,
        "confidence": rep.confidence,
        "horizons": horizons,
        "episodes": episodes,
        "path": None
        if path is None
        else {
            "stop_pct": path.stop_pct,
            "target_pct": path.target_pct,
            "episodes": path.episodes,
            "target_first": path.target_first,
            "stop_first": path.stop_first,
            "neither": path.neither,
        },
        "notes": list(rep.notes),
    }


def rules_out(thesis: Any) -> list[dict[str, Any]]:
    """Stored invalidation rules as written (``label`` + ``stats.conditions`` JSON)."""
    return [
        {
            "label": str(r.get("label") or ""),
            "condition": r["condition"] if isinstance(r.get("condition"), dict) else None,
        }
        for r in stored_rules(thesis)
    ]


def rule_check_out(c: RuleCheck) -> dict[str, Any]:
    return {
        "label": c.label,
        "source": c.source,
        "quantified": c.quantified,
        "status": c.status,
        "summary": c.summary,
        "detail": list(c.detail),
    }


def pick_thesis(theses: list[Any]) -> Any | None:
    if not theses:
        return None
    return min(theses, key=lambda x: (LIGHT_ORDER.get(x.plan_light or "", 9), x.id))


def plan_out(theses: list[Any]) -> dict[str, Any] | None:
    t = pick_thesis(theses)
    if t is None:
        return None
    try:
        reasons = json.loads(t.plan_reasons) if t.plan_reasons else []
    except ValueError:
        reasons = []
    return {
        "id": t.id,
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
        "invalidation": None,
    }


def position_out(positions: list[Any], price: float | None) -> dict[str, Any] | None:
    if not positions:
        return None
    qty = sum(float(p.qty) for p in positions)
    cost = sum(float(p.qty) * float(p.avg_cost) for p in positions) / qty if qty else None
    pnl = round(price / cost - 1, 6) if price and cost else None
    return {
        "qty": qty,
        "avg_cost": cost,
        "market_value": round(qty * price) if price else None,
        "pnl": pnl,
    }


def journal_out(rows: list[Any]) -> list[dict[str, Any]]:
    def val(e: Any) -> Any:
        return getattr(e, "value", e)

    return [
        {
            "id": d.id,
            "type": val(d.decision_type),
            "at": d.decision_at,
            "price": d.price_at_decision,
            "quantity": d.quantity,
            "rationale": d.rationale,
            "verdict": val(d.outcome_verdict) if d.outcome_verdict is not None else None,
            "pnl": None if d.outcome_pnl_pct is None else round(d.outcome_pnl_pct / 100, 6),
        }
        for d in rows
    ]


class TickerScreenQuery:
    def __init__(
        self,
        session_factory: Callable[[], Any],
        quote_service: Any,
        baserate_service: Any,
        ohlcv_service: Any,
        stats_service: Any | None = None,
    ) -> None:
        self._sessions = session_factory
        self._quotes = quote_service
        self._baserate = baserate_service
        self._ohlcv = ohlcv_service
        self._stats = stats_service

    async def _invalidation(self, thesis: Any, t: str) -> list[dict[str, Any]] | None:
        """Today's status of the plan's stored rules; None without a stats service or rules."""
        rules = stored_rules(thesis)
        if self._stats is None or not rules:
            return None
        checks = await InvalidationRuleService(self._stats).evaluate(t, rules)
        return [rule_check_out(c) for c in checks]

    async def _quote(self, t: str) -> Any:
        return await self._quotes.get_quote(t)

    async def _evidence(self, t: str) -> Any:
        return await self._baserate.analyze(t)

    async def _candles(self, t: str) -> list[dict[str, Any]]:
        candles = await self._ohlcv.get_latest_candles(t, CANDLES)
        return [{"date": c.date, "close": float(c.close)} for c in candles]

    async def _plans(self, user_id: str, t: str) -> list[Any]:
        from sqlalchemy import func, select  # noqa: PLC0415

        from src.thesis.models import Thesis  # noqa: PLC0415
        from src.thesis.plan_service import OPEN_STATUSES  # noqa: PLC0415

        async with self._sessions() as session:
            stmt = select(Thesis).where(
                Thesis.user_id == user_id,
                func.upper(Thesis.ticker) == t,
                Thesis.status.in_(OPEN_STATUSES),
            )
            return list((await session.execute(stmt)).scalars().all())

    async def _positions(self, user_id: str, t: str) -> list[Any]:
        from src.portfolio.repository import PortfolioRepository  # noqa: PLC0415

        async with self._sessions() as session:
            positions = await PortfolioRepository(session).list_open_positions(user_id)
            return [p for p in positions if p.ticker.upper() == t]

    async def _journal(self, user_id: str, t: str) -> list[Any]:
        from sqlalchemy import func, select  # noqa: PLC0415

        from src.thesis.models import DecisionLog, DecisionType  # noqa: PLC0415

        async with self._sessions() as session:
            stmt = (
                select(DecisionLog)
                .where(
                    DecisionLog.user_id == user_id,
                    func.upper(DecisionLog.ticker) == t,
                    DecisionLog.decision_type != DecisionType.PRETRADE_ADVICE,
                )
                .order_by(DecisionLog.decision_at.desc(), DecisionLog.id.desc())
                .limit(JOURNAL_LIMIT)
            )
            return list((await session.execute(stmt)).scalars().all())

    async def _watched(self, user_id: str, t: str) -> bool:
        from src.watchlist.repository import WatchlistRepository  # noqa: PLC0415

        async with self._sessions() as session:
            items = await WatchlistRepository(session).list_for_user(user_id)
            return any(i.ticker.upper() == t for i in items)

    async def _stories(
        self, user_id: str, t: str, report: Any, position: dict[str, Any] | None
    ) -> list[dict[str, Any]]:
        loader = StoryLoader(self._stats)
        async with self._sessions() as session:
            buys = await buy_dates(session, user_id)
        main = report.outcomes.get(MAIN_HORIZON) if report is not None else None
        return await loader.stories(
            t,
            report,
            held=position is not None,
            pnl=position["pnl"] if position else None,
            typical_drawdown=main.avg_max_drawdown if main is not None else None,
            position_value=position["market_value"] if position else None,
            chases=await loader.user_chases(buys),
        )

    async def run(self, user_id: str, ticker: str) -> tuple[dict[str, Any], list[str]]:
        t = ticker.upper()
        results = await asyncio.gather(
            self._quote(t),
            self._evidence(t),
            self._candles(t),
            self._plans(user_id, t),
            self._positions(user_id, t),
            self._journal(user_id, t),
            self._watched(user_id, t),
            return_exceptions=True,
        )
        partial: list[str] = []
        ok: dict[str, Any] = {}
        for name, res in zip(PANELS, results, strict=True):
            if isinstance(res, BaseException):
                logger.warning(
                    "readmodel.ticker_screen.panel_failed",
                    panel=name,
                    ticker=t,
                    error_type=type(res).__name__,
                )
                partial.append(name)
                ok[name] = None
            else:
                ok[name] = res
        quote = quote_out(ok["quote"])
        candles = ok["candles"] or []
        # Without a quote, value the position at the last close we have.
        price = quote["price"] if quote else (candles[-1]["close"] if candles else None)
        plan = plan_out(ok["plan"] or [])
        thesis = pick_thesis(ok["plan"] or [])
        if plan is not None and thesis is not None:
            try:
                plan["invalidation"] = await self._invalidation(thesis, t)
            except Exception as exc:  # noqa: BLE001 — optional panel, never fails the screen
                logger.warning(
                    "readmodel.ticker_screen.panel_failed",
                    panel="invalidation",
                    ticker=t,
                    error_type=type(exc).__name__,
                )
                partial.append("invalidation")
        position = position_out(ok["position"] or [], price)
        stories: list[dict[str, Any]] = []
        # Failed evidence would wrongly read "no history": no stories then.
        if self._stats is not None and "evidence" not in partial:
            try:
                stories = await asyncio.wait_for(
                    self._stories(user_id, t, ok["evidence"], position), STORIES_BUDGET_S
                )
            except Exception as exc:  # noqa: BLE001 — optional panel, never fails the screen
                logger.warning(
                    "readmodel.ticker_screen.panel_failed",
                    panel="stories",
                    ticker=t,
                    error_type=type(exc).__name__,
                )
                partial.append("stories")
        data = {
            "ticker": t,
            "quote": quote,
            "evidence": evidence_out(ok["evidence"]),
            "candles": candles,
            "plan": plan,
            "position": position,
            "journal": journal_out(ok["journal"] or []),
            "watched": bool(ok["watched"]),
            "stories": stories,
        }
        return data, partial
