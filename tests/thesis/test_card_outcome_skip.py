"""Base rate card rows (PRETRADE_ADVICE, active_signal=BASE_RATE_CARD) are never scored."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select

from src.thesis.decision_service import DecisionService
from src.thesis.models import CARD_ADVICE_SIGNAL, DecisionLog, DecisionType, OutcomeVerdict
from src.thesis.outcome_filler_service import OutcomeFillerService
from src.thesis.pretrade_card import CARD_MARKER

USER = "u-card"


class _Quotes:
    async def get_quote(self, ticker: str) -> Any:
        return SimpleNamespace(close=30000.0, price=30000.0)


def _row(signal: str | None, decision_type: DecisionType = DecisionType.PRETRADE_ADVICE) -> Any:
    return DecisionLog(
        user_id=USER,
        ticker="HPG",
        decision_type=decision_type,
        decision_at=datetime.now(UTC) - timedelta(days=40),
        price_at_decision=25000.0,
        active_signal=signal,
        rationale="test",
        review_horizon_days=30,
    )


def test_card_marker_is_the_model_constant() -> None:
    assert CARD_MARKER == CARD_ADVICE_SIGNAL == "BASE_RATE_CARD"


async def test_filler_skips_card_rows_and_scores_the_rest(session: Any) -> None:
    card, bullish, buy = _row(CARD_ADVICE_SIGNAL), _row("BULLISH"), _row(None, DecisionType.BUY)
    session.add_all([card, bullish, buy])
    await session.flush()

    assert await OutcomeFillerService(session, _Quotes()).fill_pending_outcomes(USER) == 2

    assert (card.outcome_verdict, card.outcome_pnl_pct, card.outcome_evaluated_at) == (
        None,
        None,
        None,
    )
    assert bullish.outcome_verdict == OutcomeVerdict.CORRECT
    assert buy.outcome_verdict == OutcomeVerdict.CORRECT
    # A second run does not touch the card either (it is filtered in SQL, not re-fetched).
    assert await OutcomeFillerService(session, _Quotes()).fill_pending_outcomes(USER) == 0
    assert card.outcome_verdict is None


async def test_card_rows_do_not_enter_the_hit_rate_query(session: Any) -> None:
    """Same predicate as readmodel.accuracy_projection: evaluated = verdict IS NOT NULL."""
    # Keep references: SQLite reloads DateTime(timezone=True) as naive (Postgres does not).
    rows = [_row(CARD_ADVICE_SIGNAL), _row(CARD_ADVICE_SIGNAL), _row("BEARISH")]
    session.add_all(rows)
    await session.flush()
    await OutcomeFillerService(session, _Quotes()).fill_pending_outcomes(USER)

    verdicts = (
        await session.execute(
            select(DecisionLog.outcome_verdict).where(
                DecisionLog.user_id == USER,
                DecisionLog.decision_type == "PRETRADE_ADVICE",
                DecisionLog.outcome_verdict.is_not(None),
            )
        )
    ).scalars()
    assert list(verdicts) == [OutcomeVerdict.INCORRECT]  # only the BEARISH advice is scored


async def test_evaluate_outcome_refuses_card_rows(session: Any) -> None:
    card = _row(CARD_ADVICE_SIGNAL)
    session.add(card)
    await session.flush()
    svc = DecisionService(session, quote_service=_Quotes())
    with pytest.raises(ValueError, match="no prediction"):
        await svc.evaluate_outcome(card.id)
    assert card.outcome_verdict is None


async def test_replay_never_claims_card_rows(session: Any) -> None:
    card, real = _row(CARD_ADVICE_SIGNAL), _row(None, DecisionType.BUY)
    session.add_all([card, real])
    await session.commit()
    claimed = await DecisionService(session).claim_pending_replays()
    assert [r.id for r in claimed] == [real.id]
