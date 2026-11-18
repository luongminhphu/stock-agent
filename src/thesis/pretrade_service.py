"""PreTradeService — builds the /pretrade Base rate card.
Owner: thesis segment.

PR 2E (owner direction 18/11/2026): the app does not forecast and does not give buy/sell
signals. /pretrade no longer asks the AI for a verdict (BULLISH/BEARISH + proceed); it returns a
``BaseRateCard``:

- stats (``market.StatsService``): base rate of the ticker's current state (Close vs MA50 and
  MA200), drawdown, liquidity incl. sessions to exit the intended quantity, volatility regime;
- deterministic risk checks (kept from P1 / Wave 2 / Wave 8.2): selling or reducing without a
  Position, "reduce" that is a full sale, averaging down; plus quantity above the sizing cap,
  slow exit and triggered thesis invalidation rules (warnings, never blocking);
- invalidation of the active thesis (``thesis.invalidation_rules``), quantified or flagged
  "chưa định lượng";
- explanation: ``ai.agents.PreTradeAgent.explain`` reads the numbers in plain Vietnamese and is
  checked by ``stats.language``; when it is rejected or the AI fails, the engine's own
  summaries are shown instead.

``check_card`` returns the card. ``check`` keeps the legacy ``PreTradeCheckOutput`` shape for
the api v1 route and the Discord embed (``BaseRateCard.to_legacy_output``) until they render
the card; the card itself travels in ``base_rate_card``. Each call is persisted as a
PRETRADE_ADVICE DecisionLog row (no schema change: ``active_signal`` holds the
``BASE_RATE_CARD`` marker, ``advice_proceed`` whether no risk check blocked).

Does NOT own: quote fetching, statistics (market), position sizing (portfolio), prompts (ai).
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.ai.agents.pretrade import PreTradeAgent
from src.ai.schemas import PreTradeCheckOutput, TradeDecision
from src.market.quote_service import QuoteService
from src.platform.logging import get_logger
from src.stats.common import Unavailable, summary
from src.stats.conditions import And, PriceVsMA
from src.stats.invalidation import InvalidationRule
from src.stats.language import find_forbidden
from src.stats.liquidity import ExitEstimate
from src.thesis.invalidation_rules import InvalidationRuleService, RuleCheck
from src.thesis.pretrade_card import (
    CARD_MARKER,
    BaseRateCard,
    Explanation,
    RiskCheck,
    StatKind,
    StatSection,
    baserate_data,
    fallback_explanation,
)
from src.thesis.repository import ThesisRepository

if TYPE_CHECKING:
    from src.portfolio.position_sizing_service import SizingResult

logger = get_logger(__name__)

# Exit slower than this many sessions (at the engine's participation rate) is flagged.
SLOW_EXIT_SESSIONS = 5

STAT_KINDS: tuple[StatKind, ...] = ("baserate", "drawdown", "liquidity", "vol_regime")

# Probe read through StatsService.invalidation to learn the ticker's current MA state.
_STATE_PROBE = InvalidationRule(
    label="Trạng thái giá so với MA50 và MA200",
    condition=And(
        conditions=[PriceVsMA(window=50, side="above"), PriceVsMA(window=200, side="above")]
    ),
)


class PreTradeService:
    """Entry point for /pretrade (api v1 and Discord)."""

    def __init__(
        self,
        session: AsyncSession,
        quote_service: QuoteService,
        pretrade_agent: PreTradeAgent,
        market_regime_service: Any | None = None,
        ticker_context_service: Any | None = None,
        stats_service: Any | None = None,
    ) -> None:
        self._session = session
        self._quote_service = quote_service
        self._agent = pretrade_agent
        # Wave C2: market.TickerContextService — None → quote_service only.
        self._ticker_context_service = ticker_context_service
        # Accepted for caller compatibility; the card holds no market-regime opinion (2E).
        self._market_regime_service = market_regime_service
        # None → resolved lazily from platform.bootstrap (api/bot do not pass it yet).
        self._stats_service = stats_service
        self._thesis_repo = ThesisRepository(session)
        # P2b: id of the PRETRADE_ADVICE row of the last check — adapters return it to the UI
        # so the later order links the advice it saw.
        self.last_advice_id: int | None = None
        self.last_card: BaseRateCard | None = None

    async def check(
        self,
        ticker: str,
        user_id: str,
        intended_action: str | TradeDecision = TradeDecision.BUY,
        quantity: int | None = None,
    ) -> PreTradeCheckOutput:
        """Legacy shape of ``check_card`` (api v1 + Discord until they render the card)."""
        card = await self.check_card(ticker, user_id, intended_action, quantity)
        return card.to_legacy_output()

    async def check_card(
        self,
        ticker: str,
        user_id: str,
        intended_action: str | TradeDecision = TradeDecision.BUY,
        quantity: int | None = None,
    ) -> BaseRateCard:
        """Base rate card for the order the investor is about to place.

        intended_action: BUY (open/add), SELL (close), REDUCE (partial sale), HOLD.
        quantity: intended shares — used for sessions-to-exit and the sizing-cap check.
        """
        ticker = ticker.upper().strip()
        action = self._normalize_action(intended_action)
        logger.info(
            "pretrade_service.start",
            ticker=ticker,
            user_id=user_id,
            intended_action=action,
            quantity=quantity,
        )

        price = await self._fetch_price(ticker)
        position = await self._fetch_open_position(ticker, user_id)
        thesis = await self._fetch_active_thesis(ticker, user_id)

        exit_value = self._exit_value(action, quantity, position, price)
        stats, state_label, as_of = await self._build_stats(ticker, exit_value)
        invalidation = await self._evaluate_invalidation(thesis)

        sizing_result = (
            await self._compute_sizing(ticker=ticker, user_id=user_id, price=price)
            if action == TradeDecision.BUY and price
            else None
        )
        risk_checks = self._risk_checks(
            ticker=ticker,
            action=action,
            quantity=quantity,
            position=position,
            sizing=sizing_result,
            stats=stats,
            invalidation=invalidation,
        )

        deterministic = self._deterministic_summary(ticker, stats)
        card = BaseRateCard(
            ticker=ticker,
            intended_action=action,
            quantity=quantity,
            price=price or None,
            as_of=as_of,
            state_label=state_label,
            summary=deterministic,
            stats=stats,
            risk_checks=risk_checks,
            invalidation=invalidation,
            sizing_note=sizing_result.to_note() if sizing_result is not None else "",
            explanation=fallback_explanation(stats, deterministic),
        )
        explanation = await self._explain(card)
        if explanation is not None:
            card = card.model_copy(update={"explanation": explanation})

        self.last_card = card
        self.last_advice_id = await self._persist_advice(
            ticker=ticker, user_id=user_id, price=price, card=card
        )
        logger.info(
            "pretrade_service.done",
            ticker=ticker,
            intended_action=action,
            blocking=len(card.blocking),
            explanation=card.explanation.source,
            stats_available=[k for k, s in stats.items() if s.available],
        )
        return card

    # ------------------------------------------------------------------
    # Statistics
    # ------------------------------------------------------------------

    def _stats(self) -> Any | None:
        if self._stats_service is None:
            try:
                from src.platform.bootstrap import get_stats_service  # noqa: PLC0415

                self._stats_service = get_stats_service()
            except Exception as exc:  # noqa: BLE001 — not bootstrapped: stats unavailable
                logger.warning("pretrade_service.stats_unwired", error_type=type(exc).__name__)
                return None
        return self._stats_service

    async def _build_stats(
        self, ticker: str, exit_value: float | None
    ) -> tuple[dict[str, StatSection], str | None, date | None]:
        """Stat sections, the current-state label and the session the state was read on."""
        stats_service = self._stats()
        if stats_service is None:
            reason = "Chưa nối dịch vụ thống kê."
            return {k: StatSection.unavailable(k, reason) for k in STAT_KINDS}, None, None

        async def guarded(name: str, coro: Any) -> Any:
            try:
                return await coro
            except Exception as exc:  # noqa: BLE001 — one failing statistic never hides the rest
                logger.warning(
                    "pretrade_service.stats_failed",
                    ticker=ticker,
                    analysis=name,
                    error_type=type(exc).__name__,
                )
                return Unavailable(reason="Không tính được số liệu này lúc này.")

        probe, drawdown, liquidity, vol = await asyncio.gather(
            guarded("state", stats_service.invalidation(_STATE_PROBE, ticker)),
            guarded("drawdown", stats_service.drawdown(ticker)),
            guarded("liquidity", stats_service.liquidity(ticker, exit_value)),
            guarded("vol_regime", stats_service.vol_regime(ticker)),
        )

        state_label: str | None = None
        as_of: date | None = None
        if isinstance(probe, Unavailable):
            baserate = StatSection.unavailable("baserate", probe.reason)
        elif not probe.defined or len(probe.reading.parts) != 2:
            baserate = StatSection.unavailable(
                "baserate", f"Lịch sử giá của {ticker} chưa đủ dài để tính MA200."
            )
        else:
            as_of = probe.as_of
            above50, above200 = (p.holds for p in probe.reading.parts)
            condition = And(
                conditions=[
                    PriceVsMA(window=50, side="above" if above50 else "below"),
                    PriceVsMA(window=200, side="above" if above200 else "below"),
                ]
            )
            state_label = condition.label_vi()
            report = await guarded("baserate", stats_service.baserate(ticker, condition))
            baserate = StatSection.from_report(
                "baserate",
                report,
                None if isinstance(report, Unavailable) else baserate_data(report),
            )

        sections = {
            "baserate": baserate,
            "drawdown": StatSection.from_report(
                "drawdown",
                drawdown,
                None if isinstance(drawdown, Unavailable) else _drawdown_data(drawdown),
            ),
            "liquidity": StatSection.from_report(
                "liquidity",
                liquidity,
                None if isinstance(liquidity, Unavailable) else _liquidity_data(liquidity),
            ),
            "vol_regime": StatSection.from_report(
                "vol_regime",
                vol,
                None if isinstance(vol, Unavailable) else _vol_data(vol),
            ),
        }
        return sections, state_label, as_of

    @staticmethod
    def _exit_value(
        action: TradeDecision, quantity: int | None, position: Any | None, price: float
    ) -> float | None:
        """VND value whose exit time the card shows (intended quantity, else the Position)."""
        if not price:
            return None
        qty: float | None = float(quantity) if quantity else None
        if qty is None and position is not None and action != TradeDecision.BUY:
            try:
                qty = float(position.qty)
            except (TypeError, ValueError):
                qty = None
        return qty * price if qty else None

    @staticmethod
    def _deterministic_summary(ticker: str, stats: dict[str, StatSection]) -> str:
        base = stats["baserate"]
        if base.available and base.summary:
            return base.summary
        reason = (base.reason or "chưa có dữ liệu.").rstrip(".")
        return summary(f"Chưa có Base rate cho {ticker}: {reason}.")

    # ------------------------------------------------------------------
    # Deterministic risk checks
    # ------------------------------------------------------------------

    @staticmethod
    def _risk_checks(
        *,
        ticker: str,
        action: TradeDecision,
        quantity: int | None,
        position: Any | None,
        sizing: SizingResult | None,
        stats: dict[str, StatSection],
        invalidation: list[RuleCheck],
    ) -> list[RiskCheck]:
        """Fixed rules — the only part of the card that can block an order."""
        checks: list[RiskCheck] = []
        if action in (TradeDecision.SELL, TradeDecision.REDUCE) and position is None:
            verb = "bán" if action == TradeDecision.SELL else "giảm"
            checks.append(
                RiskCheck(
                    code="no_position",
                    level="block",
                    message=(
                        f"Không có Position {ticker} đang mở trong Portfolio — không có gì để "
                        f"{verb}. Nếu đã giao dịch ngoài hệ thống, ghi lệnh mua trước."
                    ),
                )
            )
        if (
            action == TradeDecision.REDUCE
            and position is not None
            and quantity
            and quantity >= position.qty
        ):
            checks.append(
                RiskCheck(
                    code="reduce_is_full_sale",
                    level="block",
                    message=(
                        f"Số lượng giảm {quantity:,} ≥ Position {position.qty:,.0f} cp — "
                        "đây là bán toàn bộ, không phải giảm tỷ trọng."
                    ),
                )
            )
        if sizing is not None and sizing.cap_reason == "averaging_down_blocked":
            # Wave 8.2 (Livermore): never add to a losing Position — enforced in code.
            checks.append(
                RiskCheck(
                    code="averaging_down",
                    level="block",
                    message=(
                        "Bình quân giá xuống bị chặn: giá hiện tại thấp hơn Avg cost của "
                        "Position đang mở (không mua thêm để cứu một Position đang thua)."
                    ),
                )
            )
        elif (
            sizing is not None
            and quantity
            and sizing.cap_reason != "invalid"
            and quantity > sizing.max_qty
        ):
            checks.append(
                RiskCheck(
                    code="above_sizing_cap",
                    level="warn",
                    message=(
                        f"Số lượng dự kiến {quantity:,} cp vượt mức tối đa {sizing.max_qty:,} cp "
                        "theo Risk per trade của Portfolio."
                    ),
                )
            )
        exit_sessions = stats["liquidity"].data.get("exit_sessions")
        if isinstance(exit_sessions, int) and exit_sessions > SLOW_EXIT_SESSIONS:
            checks.append(
                RiskCheck(
                    code="slow_exit",
                    level="warn",
                    message=(
                        f"Cần khoảng {exit_sessions} phiên để bán hết số lượng này nếu mỗi phiên "
                        f"chỉ bán một phần nhỏ khối lượng thường ngày (trên {SLOW_EXIT_SESSIONS} "
                        "phiên)."
                    ),
                )
            )
        for rule in invalidation:
            if rule.triggered:
                checks.append(
                    RiskCheck(
                        code="thesis_invalidation",
                        level="warn",
                        message=f"Điều kiện sai của Thesis đang xảy ra: {rule.label}.",
                    )
                )
        return checks

    # ------------------------------------------------------------------
    # AI explanation and thesis invalidation
    # ------------------------------------------------------------------

    async def _explain(self, card: BaseRateCard) -> Explanation | None:
        """AI reading of the numbers; None keeps the deterministic fallback."""
        try:
            result = await self._agent.explain(card.facts_for_ai())
        except Exception as exc:  # noqa: BLE001 — AI down/over budget: keep the numbers
            logger.warning(
                "pretrade_service.explain_failed",
                ticker=card.ticker,
                error_type=type(exc).__name__,
            )
            return None
        if result is None:
            return None
        found = sorted({n for t in (result.summary, *result.points) for n in find_forbidden(t)})
        if found:  # defence in depth: the agent already validates and retries once
            logger.warning("ai.pretrade.language_rejected", ticker=card.ticker, found=found)
            return None
        return Explanation(source="ai", summary=result.summary, points=list(result.points))

    async def _evaluate_invalidation(self, thesis: Any | None) -> list[RuleCheck]:
        if thesis is None:
            return []
        stats_service = self._stats()
        if stats_service is None:
            return []
        try:
            return await InvalidationRuleService(stats_service).evaluate_thesis(thesis)
        except Exception as exc:  # noqa: BLE001 — invalidation is context, never blocks
            logger.warning(
                "pretrade_service.invalidation_failed",
                ticker=getattr(thesis, "ticker", None),
                error_type=type(exc).__name__,
            )
            return []

    # ------------------------------------------------------------------
    # Intended action
    # ------------------------------------------------------------------

    @staticmethod
    def _normalize_action(value: str | TradeDecision) -> TradeDecision:
        raw = str(getattr(value, "value", value)).upper().strip()
        aliases = {
            "MUA": "BUY",
            "BAN": "SELL",
            "BÁN": "SELL",
            "GIAM": "REDUCE",
            "GIẢM": "REDUCE",
            "GIU": "HOLD",
            "GIỮ": "HOLD",
            "ADD": "BUY",
        }
        raw = aliases.get(raw, raw)
        try:
            return TradeDecision(raw)
        except ValueError as exc:
            raise ValueError(
                f"intended_action không hợp lệ: {value!r} (BUY | SELL | REDUCE | HOLD)"
            ) from exc

    # ------------------------------------------------------------------
    # Data sources — each is best-effort and never blocks the card
    # ------------------------------------------------------------------

    async def _fetch_price(self, ticker: str) -> float:
        """Current price (TickerContext quote when wired, else QuoteService)."""
        ctx = await self._fetch_ticker_context(ticker)
        quote = ctx.quote if ctx is not None else await self._quote_service.get_quote(ticker)
        try:
            return float(quote.price or 0.0)
        except (TypeError, ValueError):
            return 0.0

    async def _fetch_ticker_context(self, ticker: str) -> Any | None:
        """Best-effort TickerContext; None → caller falls back to get_quote."""
        if self._ticker_context_service is None:
            return None
        try:
            return await self._ticker_context_service.get(ticker)
        except Exception as exc:
            logger.warning("pretrade_service.ticker_context_failed", ticker=ticker, error=str(exc))
            return None

    async def _fetch_open_position(self, ticker: str, user_id: str) -> Any | None:
        """Open Position from the portfolio segment. Best-effort, None on error/absence."""
        try:
            from src.portfolio.repository import PortfolioRepository

            return await PortfolioRepository(self._session).get_open_position(user_id, ticker)
        except Exception as exc:
            logger.warning("pretrade_service.position_lookup_failed", ticker=ticker, error=str(exc))
            return None

    async def _fetch_active_thesis(self, ticker: str, user_id: str) -> Any | None:
        """Active thesis of this user for the ticker (assumptions loaded). Best-effort."""
        try:
            return await self._thesis_repo.get_active_by_user_and_ticker(
                user_id=user_id, ticker=ticker
            )
        except Exception as exc:
            logger.warning(
                "pretrade_service.thesis_lookup_failed",
                ticker=ticker,
                error_type=type(exc).__name__,
            )
            return None

    async def _compute_sizing(
        self, *, ticker: str, user_id: str, price: float
    ) -> SizingResult | None:
        """Quantitative position sizing from PositionSizingService. Never raises.

        Returns the raw SizingResult (not just its rendered note) so callers can inspect
        cap_reason — the averaging-down hard gate (Wave 8.2) needs the structured reason.
        """
        try:
            from src.portfolio.position_sizing_service import PositionSizingService

            svc = PositionSizingService(self._session)
            return await svc.size_for_entry(user_id=user_id, ticker=ticker, entry_price=price)
        except Exception as exc:
            logger.warning(
                "pretrade_service.sizing_failed",
                ticker=ticker,
                user_id=user_id,
                error=str(exc),
            )
            return None

    async def _persist_advice(
        self, *, ticker: str, user_id: str, price: float, card: BaseRateCard
    ) -> int | None:
        """Write the card to DecisionLog (PRETRADE_ADVICE). Never raises.

        No schema change: ``active_signal`` = ``BASE_RATE_CARD`` (a marker, not a view),
        ``advice_proceed`` = no blocking risk check, ``rationale`` = the card's human text.
        Returns the new row id (None on failure) so callers can hand it to the UI.
        """
        try:
            from src.thesis.decision_service import DecisionService

            svc = DecisionService(self._session, quote_service=self._quote_service)
            row = await svc.log_pretrade_advice(
                user_id=user_id,
                ticker=ticker,
                verdict=CARD_MARKER,
                confidence=0.0,
                rationale=card.rationale(),
                price_at_decision=price or None,
                intended_action=str(card.intended_action),
                proceed=not card.blocking,
            )
            return int(row.id) if row is not None and getattr(row, "id", None) else None
        except Exception as exc:
            logger.warning(
                "pretrade_service.persist_advice_failed",
                ticker=ticker,
                user_id=user_id,
                error=str(exc),
            )
            return None


def _drawdown_data(report: Any) -> dict[str, Any]:
    rec = report.recovery_sessions
    return {
        "current_drawdown": report.current_drawdown,
        "current_percentile": report.current_percentile,
        "n_sessions": report.n_sessions,
        "n_recovered": report.n_recovered,
        "n_unrecovered": report.n_unrecovered,
        "recovery_sessions_p10": rec.p10,
        "recovery_sessions_p50": rec.p50,
        "recovery_sessions_p90": rec.p90,
        "period_start": report.period.start.isoformat(),
        "period_end": report.period.end.isoformat(),
    }


def _liquidity_data(report: Any) -> dict[str, Any]:
    exit_ = report.exit if isinstance(report.exit, ExitEstimate) else None
    return {
        "adtv20": report.adtv20,
        "adtv60": report.adtv60,
        "exit_sessions": exit_.sessions if exit_ else None,
        "exit_position_value": exit_.position_value if exit_ else None,
        "exit_participation": exit_.participation if exit_ else None,
        "ceiling_sessions": report.ceiling_sessions,
        "floor_sessions": report.floor_sessions,
    }


def _vol_data(report: Any) -> dict[str, Any]:
    return {
        "current_vol": report.current_vol,
        "current_percentile": report.current_percentile,
        "regime": report.regime,
        "n_history": report.n_history,
    }
