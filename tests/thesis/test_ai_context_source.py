"""ThesisAIContextSource — thesis read-side injected into the ai segment (ai-no-domain)."""

from __future__ import annotations

import datetime

from src.thesis.ai_context import ActiveThesisBrief, DecisionRecord, ThesisAIContextSource
from src.thesis.models import (
    DecisionLog,
    OutcomeVerdict,
    Thesis,
    ThesisDirection,
    ThesisStatus,
)

USER = "u-ai-ctx"


def _thesis(ticker: str, status: ThesisStatus, user_id: str = USER) -> Thesis:
    return Thesis(
        user_id=user_id,
        ticker=ticker,
        title=f"{ticker} thesis",
        summary=f"{ticker} summary",
        direction=ThesisDirection.BULLISH,
        status=status,
        entry_price=100_000,
        stop_loss=90_000,
        target_price=120_000,
    )


async def test_count_active_theses_filters_status_and_user(session) -> None:
    session.add_all(
        [
            _thesis("VCB", ThesisStatus.ACTIVE),
            _thesis("HPG", ThesisStatus.ACTIVE),
            _thesis("FPT", ThesisStatus.CLOSED),
            _thesis("VNM", ThesisStatus.ACTIVE, user_id="someone-else"),
        ]
    )
    await session.flush()

    assert await ThesisAIContextSource().count_active_theses(session, USER) == 2


async def test_active_theses_projects_plain_briefs(session) -> None:
    session.add(_thesis("VCB", ThesisStatus.ACTIVE))
    await session.flush()

    briefs = await ThesisAIContextSource().active_theses(session, USER)

    assert briefs == [
        ActiveThesisBrief(ticker="VCB", direction=ThesisDirection.BULLISH, summary="VCB summary")
    ]


async def test_recent_decisions_flattens_verdict_newest_first(session) -> None:
    now = datetime.datetime.now(datetime.UTC)
    session.add_all(
        [
            DecisionLog(
                user_id=USER,
                ticker="VCB",
                decision_type="BUY",
                decision_at=now - datetime.timedelta(days=5),
                rationale="r",
                outcome_verdict=OutcomeVerdict.CORRECT,
                outcome_evaluated_at=now - datetime.timedelta(days=1),
                key_lesson="giữ kỷ luật",
                pattern_detected="early_exit",
            ),
            DecisionLog(
                user_id=USER,
                ticker="HPG",
                decision_type="BUY",
                decision_at=now - datetime.timedelta(days=1),
                rationale="r",
            ),
        ]
    )
    await session.flush()

    rows = await ThesisAIContextSource().recent_decisions(session, USER, limit=50)

    assert [type(r) for r in rows] == [DecisionRecord, DecisionRecord]
    newest, older = rows
    assert (newest.has_verdict, newest.is_correct, newest.key_lesson) == (False, False, None)
    assert (older.has_verdict, older.is_correct) == (True, True)
    assert (older.key_lesson, older.pattern_detected) == ("giữ kỷ luật", "early_exit")
