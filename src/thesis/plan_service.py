"""PlanCheckService — kiểm tra "Kế hoạch nắm giữ" mỗi ngày sau đóng cửa.

Owner: thesis segment. Không gọi AI.

Thay cho 5 bộ theo dõi chồng chéo (drift giá, drift niềm tin, watchdog AI, thủng
stop-loss, AI xác nhận vô hiệu): MỘT lượt kiểm tra sau khi giá đóng cửa đã chốt.
    1. Lấy các kế hoạch đang mở (ACTIVE / WEAKENING / PAUSED) kèm "điều tôi tin".
    2. Giá: giá đóng cửa đã đối soát (Quote.settled_price) — lấy theo lô.
    3. Trạng thái số liệu của mã (state của market.baserate) — để tự kiểm điều tôi tin.
    4. thesis.plan.evaluate_plan → đèn + lý do + tóm tắt; ghi vào theses.plan_*.
       Điều tôi tin có check_key được cập nhật status (VALID / INVALID / UNCERTAIN).
    5. Trả về danh sách kế hoạch đổi đèn → caller gửi MỘT bản tổng hợp.

Không tự đóng / vô hiệu kế hoạch — quyết định thuộc về người dùng.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from src.platform.logging import get_logger
from src.thesis.models import AssumptionStatus, Thesis, ThesisStatus
from src.thesis.plan import (
    BELIEF_FALSE,
    BELIEF_TRUE,
    BELIEF_UNKNOWN,
    BeliefInput,
    LevelSuggestion,
    PlanEvaluation,
    evaluate_plan,
    suggest_levels,
)

logger = get_logger(__name__)

OPEN_STATUSES = (ThesisStatus.ACTIVE, ThesisStatus.WEAKENING, ThesisStatus.PAUSED)
StateProvider = Callable[[str], Awaitable[Mapping[str, str] | None]]
_MAX_CONCURRENT_STATES = 3


@dataclass
class PlanChange:
    thesis_id: int
    user_id: str
    ticker: str
    title: str
    old_light: str | None
    new_light: str
    summary: str
    reasons: list[str]


class PlanError(Exception):
    """Base class for plan use-case errors (adapters map them to HTTP / Discord)."""


class UnknownTickerError(PlanError):
    def __init__(self, ticker: str) -> None:
        super().__init__(f"Không có Ticker '{ticker}'.")
        self.ticker = ticker


class InvalidPlanLevelsError(PlanError, ValueError):
    """Entry / Stop-loss / Target are inconsistent (Stop-loss < Entry < Target)."""


class PlanSourceUnavailableError(PlanError):
    """An upstream source (quote / base rate) failed; the cause is chained."""

    def __init__(self, ticker: str, source: str) -> None:
        super().__init__(f"{source} unavailable for {ticker}")
        self.ticker = ticker
        self.source = source  # "quote" | "baserate"


LIGHT_ORDER = {"do": 0, "vang": 1, "xanh": 2, "xam": 3}


def require_known_ticker(ticker: str) -> str:
    """Normalise ``ticker`` and check it is a listed symbol; raise UnknownTickerError."""
    from src.market.registry import registry  # noqa: PLC0415

    t = ticker.upper().strip()
    if registry.get(t) is None:
        raise UnknownTickerError(t)
    return t


def plan_entry_price(thesis: Thesis) -> float | None:
    """Entry of a plan: the actual fill when recorded, else the planned entry."""
    return thesis.actual_entry_price or thesis.entry_price


def validate_plan_levels(
    entry_price: float | None, stop_price: float | None, target_price: float | None
) -> None:
    """Stop-loss must be below Entry and Target above Entry (when both are given)."""
    if stop_price and entry_price and stop_price >= entry_price:
        raise InvalidPlanLevelsError("Stop-loss phải thấp hơn Entry.")
    if target_price and entry_price and target_price <= entry_price:
        raise InvalidPlanLevelsError("Target phải cao hơn Entry.")


def plan_view(thesis: Thesis, ev: PlanEvaluation, price: float | None) -> dict[str, Any]:
    """Plan + its evaluation as a plain dict (API payload and AI explain input)."""
    return {
        "id": thesis.id,
        "ticker": thesis.ticker,
        "title": thesis.title,
        "status": thesis.status.value if hasattr(thesis.status, "value") else thesis.status,
        "light": ev.light,
        "reasons": ev.reasons,
        "summary": ev.summary,
        "price": price,
        "entry_price": plan_entry_price(thesis),
        "stop_price": thesis.stop_loss,
        "target_price": thesis.target_price,
        "review_by": thesis.review_by,
        "days_left": ev.days_left,
        "pnl_pct": ev.pnl_pct,
        "to_stop_pct": ev.to_stop_pct,
        "to_target_pct": ev.to_target_pct,
        "beliefs": [
            {"text": b.text, "check_key": b.check_key, "result": b.result} for b in ev.beliefs
        ],
        "events": [
            {
                "text": c.description,
                "expected_date": c.expected_date.date() if c.expected_date else None,
                "status": c.status.value if hasattr(c.status, "value") else c.status,
            }
            for c in getattr(thesis, "catalysts", []) or []
        ],
        "checked_at": thesis.plan_checked_at,
    }


def evaluate_thesis(
    thesis: Thesis,
    price: float | None,
    today: date,
    state: Mapping[str, str] | None,
) -> PlanEvaluation:
    beliefs = [
        BeliefInput(
            a.description,
            getattr(a, "check_key", None),
            a.status.value if hasattr(a.status, "value") else str(a.status),
        )
        for a in thesis.assumptions
    ]
    return evaluate_plan(
        closed=thesis.status not in OPEN_STATUSES,
        entry_price=plan_entry_price(thesis),
        stop_price=thesis.stop_loss,
        target_price=thesis.target_price,
        review_by=thesis.review_by,
        beliefs=beliefs,
        price=price,
        today=today,
        state=state,
    )


_STATUS_FROM_RESULT = {
    BELIEF_TRUE: AssumptionStatus.VALID,
    BELIEF_FALSE: AssumptionStatus.INVALID,
    BELIEF_UNKNOWN: AssumptionStatus.UNCERTAIN,
}


class PlanCheckService:
    def __init__(
        self,
        session: Any,
        quote_service: Any = None,
        state_provider: StateProvider | None = None,
    ) -> None:
        self._session = session
        self._quotes = quote_service
        self._state = state_provider
        self._sem = asyncio.Semaphore(_MAX_CONCURRENT_STATES)

    async def _open_plans(self, user_id: str | None, plan_id: int | None = None) -> list[Thesis]:
        stmt = (
            select(Thesis)
            .where(Thesis.status.in_(OPEN_STATUSES))
            .options(selectinload(Thesis.assumptions), selectinload(Thesis.catalysts))
            .order_by(Thesis.id)
        )
        if user_id is not None:
            stmt = stmt.where(Thesis.user_id == user_id)
        if plan_id is not None:
            stmt = stmt.where(Thesis.id == plan_id)
        return list((await self._session.execute(stmt)).scalars().all())

    async def _prices(self, tickers: list[str]) -> dict[str, float]:
        if not tickers or self._quotes is None:
            return {}
        try:
            quotes = await self._quotes.get_bulk_quotes(tickers)
        except Exception as exc:  # noqa: BLE001 — thiếu giá vẫn kiểm được điều tôi tin/hạn
            logger.warning("plan_check.quotes_failed", error=str(exc))
            return {}
        return {q.ticker.upper(): q.settled_price for q in quotes}

    async def _states(self, tickers: list[str]) -> dict[str, Mapping[str, str] | None]:
        out: dict[str, Mapping[str, str] | None] = {}
        if self._state is None:
            return out

        async def one(t: str) -> None:
            async with self._sem:
                try:
                    out[t] = await self._state(t)  # type: ignore[misc]
                except Exception as exc:  # noqa: BLE001
                    logger.warning("plan_check.state_failed", ticker=t, error=str(exc))
                    out[t] = None

        await asyncio.gather(*(one(t) for t in tickers))
        return out

    async def evaluate_open(
        self, today: date, user_id: str | None = None
    ) -> list[tuple[Thesis, PlanEvaluation, float | None]]:
        """Đánh giá mọi kế hoạch đang mở (không ghi DB) — dùng cho API xem trực tiếp."""
        return await self._evaluate(await self._open_plans(user_id), today)

    async def evaluate_open_sorted(
        self, today: date, user_id: str | None = None
    ) -> list[tuple[Thesis, PlanEvaluation, float | None]]:
        """Like ``evaluate_open``, most urgent light first (red, amber, green, grey), then ticker."""
        evaluated = await self.evaluate_open(today, user_id)
        return sorted(evaluated, key=lambda row: (LIGHT_ORDER.get(row[1].light, 9), row[0].ticker))

    async def evaluate_one(
        self, plan_id: int, user_id: str, today: date
    ) -> tuple[Thesis, PlanEvaluation, float | None] | None:
        """Evaluate one open plan of ``user_id`` (no DB write); None when not found / closed."""
        evaluated = await self._evaluate(await self._open_plans(user_id, plan_id), today)
        return evaluated[0] if evaluated else None

    async def _evaluate(
        self, plans: list[Thesis], today: date
    ) -> list[tuple[Thesis, PlanEvaluation, float | None]]:
        tickers = sorted({p.ticker.upper() for p in plans})
        prices, states = await asyncio.gather(self._prices(tickers), self._states(tickers))
        out = []
        for p in plans:
            t = p.ticker.upper()
            out.append((p, evaluate_thesis(p, prices.get(t), today, states.get(t)), prices.get(t)))
        return out

    async def run(self, today: date, user_id: str | None = None) -> list[PlanChange]:
        evaluated = await self.evaluate_open(today, user_id)
        plans = [p for p, _, _ in evaluated]
        changes: list[PlanChange] = []
        now = datetime.now(UTC)
        for p, ev, _ in evaluated:
            t = p.ticker.upper()
            for a, res in zip(p.assumptions, ev.beliefs, strict=True):
                if getattr(a, "check_key", None) and res.result in _STATUS_FROM_RESULT:
                    a.status = _STATUS_FROM_RESULT[res.result]
            old = p.plan_light
            p.plan_light = ev.light
            p.plan_summary = ev.summary
            p.plan_reasons = json.dumps(ev.reasons, ensure_ascii=False)
            p.plan_checked_at = now
            if old != ev.light:
                changes.append(
                    PlanChange(p.id, p.user_id, t, p.title, old, ev.light, ev.summary, ev.reasons)
                )
        await self._session.flush()
        logger.info(
            "plan_check.done",
            plans=len(plans),
            changed=len(changes),
            red=sum(1 for p in plans if p.plan_light == "do"),
        )
        return changes


# ── Tạo kế hoạch ─────────────────────────────────────────────────────────────


@dataclass
class NewBelief:
    text: str
    check_key: str | None = None


@dataclass
class NewEvent:
    text: str
    expected_date: date | None = None


async def create_plan(
    session: Any,
    *,
    user_id: str,
    ticker: str,
    title: str,
    entry_price: float | None,
    stop_price: float | None,
    target_price: float | None,
    review_by: date | None,
    beliefs: list[NewBelief],
    events: list[NewEvent],
    note: str | None = None,
    today: date | None = None,
) -> Thesis:
    """Tạo kế hoạch (thesis) kèm điều tôi tin (assumption) và sự kiện tôi chờ (catalyst).

    check_key không hợp lệ bị bỏ (điều đó thành "tự kiểm"); hạn xem lại mặc định 3 tháng.
    Raises InvalidPlanLevelsError unless Stop-loss < Entry < Target (when given).
    """
    from src.thesis.models import Assumption, Catalyst  # noqa: PLC0415
    from src.thesis.plan import BELIEF_TEMPLATES, DEFAULT_REVIEW_DAYS  # noqa: PLC0415

    validate_plan_levels(entry_price, stop_price, target_price)
    today = today or datetime.now(UTC).date()
    thesis = Thesis(
        user_id=user_id,
        ticker=ticker.upper().strip(),
        title=title.strip(),
        summary=note,
        entry_price=entry_price,
        stop_loss=stop_price,
        target_price=target_price,
        status=ThesisStatus.ACTIVE,
        review_by=review_by or (today + timedelta(days=DEFAULT_REVIEW_DAYS)),
    )
    assumptions = []
    for b in beliefs:
        key = b.check_key if b.check_key in BELIEF_TEMPLATES else None
        text = b.text.strip() or (BELIEF_TEMPLATES[key].label if key else "")
        if text:
            assumptions.append(Assumption(description=text, check_key=key))
    thesis.assumptions = assumptions
    thesis.catalysts = [
        Catalyst(
            description=e.text.strip(),
            expected_date=datetime.combine(e.expected_date, datetime.min.time(), tzinfo=UTC)
            if e.expected_date
            else None,
        )
        for e in events
        if e.text.strip()
    ]
    session.add(thesis)
    await session.flush()
    logger.info("plan.created", thesis_id=thesis.id, ticker=thesis.ticker)
    return thesis


# ── Gợi ý khi tạo kế hoạch ───────────────────────────────────────────────────

SUGGEST_HORIZON = 60  # sessions (~3 months): base-rate main horizon the level suggestion reads


@dataclass(frozen=True)
class PlanSuggestion:
    ticker: str
    entry_price: float
    levels: LevelSuggestion
    episodes: int
    state_labels: dict[str, str]
    templates: list[dict[str, Any]]


async def suggest_for_ticker(
    ticker: str,
    entry: float | None,
    *,
    quote_service: Any,
    baserate_service: Any,
    today: date,
) -> PlanSuggestion:
    """Which beliefs currently hold for ``ticker`` + Stop-loss / Target from its base rate.

    ``entry`` defaults to the settled quote. Levels use the 60-session (main horizon) outcome and are
    rounded to the exchange tick. Raises UnknownTickerError or PlanSourceUnavailableError
    (``source`` "quote" / "baserate", cause chained).
    """
    from src.market.baserate import FEATURE_LABELS  # noqa: PLC0415
    from src.market.price_rules import snap_to_tick  # noqa: PLC0415
    from src.market.registry import registry  # noqa: PLC0415
    from src.thesis.plan import BELIEF_TEMPLATES, check_belief  # noqa: PLC0415

    t = ticker.upper()
    info = registry.get(t)
    if info is None:
        raise UnknownTickerError(t)
    if entry is None:
        try:
            entry = (await quote_service.get_quote(t)).settled_price
        except Exception as exc:  # noqa: BLE001 — adapter maps to 502
            raise PlanSourceUnavailableError(t, "quote") from exc
    try:
        rep = await baserate_service.analyze(t)
    except Exception as exc:  # noqa: BLE001 — adapter maps to 502
        raise PlanSourceUnavailableError(t, "baserate") from exc
    o = rep.outcomes.get(SUGGEST_HORIZON)
    exchange = getattr(info.exchange, "value", "")
    levels = suggest_levels(
        float(entry),
        today,
        typical_drawdown=o.avg_max_drawdown if o else None,
        median_return=o.median_return if o else None,
        p90_return=o.p90_return if o else None,
        round_to=lambda x: snap_to_tick(x, exchange),
    )
    return PlanSuggestion(
        ticker=t,
        entry_price=entry,
        levels=levels,
        episodes=o.episodes if o else 0,
        state_labels={k: FEATURE_LABELS.get(k, {}).get(v, v) for k, v in rep.state.items()},
        templates=[
            {
                "key": tpl.key,
                "label": tpl.label,
                "explain": tpl.explain,
                "now": check_belief(tpl.key, rep.state),
            }
            for tpl in BELIEF_TEMPLATES.values()
        ],
    )


# ── Giải thích bằng AI (chỉ khi người dùng bấm) ──────────────────────────────


class PlanNotFoundError(PlanError):
    def __init__(self, plan_id: int) -> None:
        super().__init__("Không tìm thấy Plan.")
        self.plan_id = plan_id


async def explain_plan(
    check: PlanCheckService,
    plan_id: int,
    user_id: str,
    today: date,
    *,
    baserate_service: Any,
    explainer: Any,
) -> Any:
    """Explain one open plan with the AI agent, fed only already computed numbers.

    The plan is evaluated (no DB write) and passed as ``plan_view``; the ticker's base
    rate goes in as a typed ``BaseRateFacts`` DTO, or is left out (logged) when it is
    unavailable. Raises PlanNotFoundError; agent errors propagate to the adapter.
    Returns the agent's ``PlanExplanation``.
    """
    from src.ai.agents.plan_explainer import BaseRateFacts  # noqa: PLC0415

    found = await check.evaluate_one(plan_id, user_id, today)
    if found is None:
        raise PlanNotFoundError(plan_id)
    plan = plan_view(*found)
    baserate: BaseRateFacts | None = None
    try:
        baserate = BaseRateFacts.from_report(await baserate_service.analyze(plan["ticker"]))
    except Exception as exc:  # noqa: BLE001 — the plan part can be explained without it
        logger.warning("plan.explain.baserate_unavailable", ticker=plan["ticker"], error=str(exc))
    return await explainer.explain(plan, baserate)
