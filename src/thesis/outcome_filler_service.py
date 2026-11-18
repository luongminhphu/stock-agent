"""OutcomeFillerService — fill missing outcomes for closed DecisionLogs.

Owner: thesis segment.
Called by OutcomeFillerScheduler after market close (15:05 ICT).

Flow:
    - Find DecisionLogs where outcome_pnl_pct IS NULL
      AND (now - decision_at).days >= review_horizon_days  (due for evaluation)
    - Fetch closing price via QuoteService (quote.close preferred over quote.price
      to avoid intra-day noise; falls back to quote.price when close is absent)
    - Compute outcome_pnl_pct = (close_price - price_at_decision) / price_at_decision * 100
    - Set outcome_price, outcome_evaluated_at, outcome_verdict
    - Persist, return count of records filled
    - Base rate card rows (PRETRADE_ADVICE with active_signal = CARD_ADVICE_SIGNAL) are
      skipped: a card makes no prediction, so all outcome fields stay NULL. Hit-rate readers
      count only rows with a verdict, so cards never enter the advice hit rate.

Verdict thresholds (Wave 3):
    _VERDICT_THRESHOLD_PCT = 2.5  (was 5.0)
    Rationale: VN market typical daily range is 1–2%. A 5% threshold caused
    almost every decision to land as MIXED. 2.5% better reflects meaningful
    price movement on HOSE/HNX/UPCoM within the review horizon.

No AI calls — pure data enrichment.
Segment boundary: imports only thesis.models and market.quote_service (via DI).
"""

from __future__ import annotations

import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.platform.logging import get_logger
from src.thesis.models import CARD_ADVICE_SIGNAL, DecisionLog, DecisionType, OutcomeVerdict

logger = get_logger(__name__)

# Threshold (%) to classify CORRECT / INCORRECT vs MIXED.
# Lowered from 5.0 → 2.5 to better match VN market typical range (1–2% daily).
_VERDICT_THRESHOLD_PCT = 2.5


class OutcomeFillerService:
    """Fill outcome fields on DecisionLogs whose review horizon has elapsed.

    Args:
        session:       AsyncSession — caller owns lifecycle + commit.
        quote_service: QuoteService instance (injected, not imported).
    """

    def __init__(self, session: AsyncSession, quote_service: Any) -> None:
        self._session = session
        self._quote_service = quote_service

    async def fill_pending_outcomes(self, user_id: str) -> int:
        """Find due DecisionLogs, fetch price, compute outcome, persist.

        Returns:
            Number of records successfully updated.
        """
        now = datetime.datetime.now(tz=datetime.UTC)

        stmt = select(DecisionLog).where(
            DecisionLog.user_id == user_id,
            DecisionLog.outcome_pnl_pct.is_(None),
            DecisionLog.price_at_decision.is_not(None),
            # Base rate cards make no prediction: never scored (NULL-safe "!=").
            or_(
                DecisionLog.active_signal.is_(None),
                DecisionLog.active_signal != CARD_ADVICE_SIGNAL,
            ),
        )
        result = await self._session.execute(stmt)
        logs = result.scalars().all()

        # Filter: only logs where review_horizon_days have elapsed
        due = [log for log in logs if (now - log.decision_at).days >= log.review_horizon_days]

        if not due:
            logger.info("outcome_filler.no_due_logs", user_id=user_id, total_pending=len(logs))
            return 0

        logger.info(
            "outcome_filler.due_logs_found",
            user_id=user_id,
            due_count=len(due),
            total_pending=len(logs),
        )

        filled = 0
        for log in due:
            try:
                quote = await self._quote_service.get_quote(log.ticker)

                # Wave 2: prefer close price to avoid intra-day noise.
                # quote.close is the official end-of-session price.
                # Fall back to quote.price when close is not available.
                close_price: float | None = getattr(quote, "close", None) or getattr(
                    quote, "price", None
                )
                # mypy M2: price_at_decision nullable → bản cũ chia cho None nếu decision
                # log được ghi không kèm giá → ZeroDivision/TypeError làm hỏng cả batch.
                if close_price is None or not log.price_at_decision:
                    logger.warning(
                        "outcome_filler.no_price",
                        ticker=log.ticker,
                        decision_log_id=log.id,
                    )
                    continue

                pnl_pct = round(
                    (close_price - log.price_at_decision) / log.price_at_decision * 100, 2
                )
                log.outcome_price = close_price
                log.outcome_pnl_pct = pnl_pct
                log.outcome_evaluated_at = now
                log.outcome_verdict = _classify_verdict(
                    pnl_pct, log.decision_type, active_signal=log.active_signal
                )
                filled += 1

                logger.info(
                    "outcome_filler.filled",
                    ticker=log.ticker,
                    decision_log_id=log.id,
                    decision_type=log.decision_type,
                    price_at_decision=log.price_at_decision,
                    outcome_price=close_price,
                    pnl_pct=pnl_pct,
                    verdict=log.outcome_verdict,
                )

            except Exception as exc:
                logger.warning(
                    "outcome_filler.skip",
                    ticker=log.ticker,
                    decision_log_id=log.id,
                    error=str(exc),
                )

        return filled


def _classify_verdict(
    pnl_pct: float,
    decision_type: DecisionType,
    *,
    active_signal: str | None = None,
) -> OutcomeVerdict:
    """Classify outcome verdict based on pnl_pct and decision direction.

    BUY / ADD  — long side: positive pnl = CORRECT, negative = INCORRECT.
    SELL / REDUCE — short side: negative pnl = CORRECT, positive = INCORRECT.
    HOLD       — direction-neutral: use absolute magnitude.
    Within ±_VERDICT_THRESHOLD_PCT → MIXED.
    """
    # Wave 1: PRETRADE_ADVICE rows store the AI's directional view in
    # active_signal ("BULLISH" | "BEARISH" | anything else = neutral).
    # The price movement after the advice is compared against that view, so
    # the system can finally measure whether pre-trade advice was any good.
    if decision_type == DecisionType.PRETRADE_ADVICE:
        return _classify_pretrade_advice_verdict(pnl_pct, active_signal)

    buy_side = decision_type in (DecisionType.BUY, DecisionType.ADD)
    sell_side = decision_type in (DecisionType.SELL, DecisionType.REDUCE)

    if buy_side:
        if pnl_pct >= _VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.CORRECT
        if pnl_pct <= -_VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.INCORRECT
    elif sell_side:
        if pnl_pct <= -_VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.CORRECT
        if pnl_pct >= _VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.INCORRECT
    else:  # HOLD
        if pnl_pct >= _VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.CORRECT
        if pnl_pct <= -_VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.INCORRECT

    return OutcomeVerdict.MIXED


def _classify_pretrade_advice_verdict(pnl_pct: float, active_signal: str | None) -> OutcomeVerdict:
    """Verdict for PRETRADE_ADVICE rows, judged against the AI's stored view.

    active_signal carries the AI directional view at advice time:
      "BULLISH" → price rising confirms the advice (same side as BUY).
      "BEARISH" → price falling confirms the advice (same side as SELL).
      anything else (incl. "NEUTRAL" / None) → treated like HOLD:
        a big move either way means the neutral call missed it.
    """
    signal = (active_signal or "").upper()

    if signal == "BULLISH":
        if pnl_pct >= _VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.CORRECT
        if pnl_pct <= -_VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.INCORRECT
    elif signal == "BEARISH":
        if pnl_pct <= -_VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.CORRECT
        if pnl_pct >= _VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.INCORRECT
    else:
        if pnl_pct >= _VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.CORRECT
        if pnl_pct <= -_VERDICT_THRESHOLD_PCT:
            return OutcomeVerdict.INCORRECT

    return OutcomeVerdict.MIXED
