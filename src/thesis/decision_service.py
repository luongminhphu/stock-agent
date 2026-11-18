"""Decision service for Decision Replay & Learning Loop.

Owner: thesis segment.

Responsibilities:
- Persist immutable decision logs (BUY / SELL / HOLD / ADD / REDUCE).
- Freeze relevant thesis + market context at decision time.
- Evaluate realized outcome after a review horizon (30/90 days, configurable).
- Call ReplayAgent to produce personalized lessons.
- Persist AI-generated key_lesson and pattern_detected back to DecisionLog.
- After persisting a key_lesson, request an AI review of the linked thesis
  (lesson → thesis review loop closure).

Non-responsibilities:
- Does not send notifications.
- Does not own readmodel projections.
- Does not execute trades.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.ai.prompts.replay import ReplayContext
from src.platform.logging import get_logger
from src.thesis.models import (
    CARD_ADVICE_SIGNAL,
    DecisionLog,
    DecisionType,
    OutcomeVerdict,
    Thesis,
)
from src.thesis.repository import ThesisRepository

logger = get_logger(__name__)

_VALID_DECISION_TYPES = {"BUY", "SELL", "HOLD", "ADD", "REDUCE", "PRETRADE_ADVICE"}
_VALID_OUTCOME_VERDICTS = {"CORRECT", "INCORRECT", "MIXED"}
_DEFAULT_REVIEW_HORIZON_DAYS = 30

# S-13 — AI lesson work queue on DecisionLog.lesson_status.
LESSON_PENDING = "pending"
LESSON_RUNNING = "running"
LESSON_DONE = "done"
LESSON_FAILED = "failed"  # gave up after REPLAY_MAX_ATTEMPTS AI failures
REPLAY_MAX_ATTEMPTS = 3
REPLAY_BATCH_LIMIT = 25
_REPLAY_CLAIM_STALE = timedelta(minutes=30)


def _aware(ts: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as UTC."""
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=UTC)


# Wave E3b — cửa sổ tối đa (ngày) giữa PRETRADE_ADVICE và hành động thật để coi là
# "có liên quan" tới lời khuyên đó.
_PRETRADE_ADHERENCE_WINDOW_DAYS = 7
ADHERENCE_FOLLOWED = "followed_advice"
ADHERENCE_IGNORED = "ignored_advice"


def _normalize_user_action(action_type: str) -> str | None:
    """BUY/ADD → BUY · SELL/REDUCE → SELL · HOLD → HOLD · khác → None."""
    a = (action_type or "").upper().strip()
    if a in ("BUY", "ADD"):
        return "BUY"
    if a in ("SELL", "REDUCE"):
        return "SELL"
    if a == "HOLD":
        return "HOLD"
    return None


def _adherence_followed(
    *,
    action: str,
    advice_action: str | None,
    advice_proceed: bool | None,
    verdict: str,
) -> bool:
    """Rule 'có nghe AI không' — thuần hàm để test được từng nhánh."""
    if advice_proceed is not None and advice_action is not None:
        did_the_asked_action = action == advice_action
        return did_the_asked_action if advice_proceed else not did_the_asked_action
    # Fallback advice cũ: theo verdict cổ phiếu
    return (action == "BUY" and verdict == "BULLISH") or (action == "SELL" and verdict == "BEARISH")


# Threshold for verdict classification (percentage points).
# price movement >= +_VERDICT_THRESHOLD_PCT → CORRECT for bullish decisions.
# price movement <= -_VERDICT_THRESHOLD_PCT → INCORRECT for bullish decisions.
_VERDICT_THRESHOLD_PCT = 5.0

# Execution signal actions accepted from external callers (e.g. Discord reactions).
_EXECUTION_ACTION_MAP = {
    "buy": "BUY",
    "sell": "SELL",
    "bought": "BUY",
    "sold": "SELL",
}


class DecisionNotFoundError(Exception):
    """Raised when a decision is not found or not owned by the requesting user."""


@dataclass
class DecisionReplayEnvelope:
    """Kết quả 1 lần replay — contract cho scheduler/bot/api (không lộ ORM)."""

    decision_id: int
    ticker: str
    outcome_verdict: str | None
    replay: Any | None
    decision_type: str | None = None
    outcome_pnl_pct: float | None = None


class DecisionService:
    def __init__(
        self,
        session: AsyncSession,
        quote_service: Any | None = None,
        replay_agent: Any | None = None,
    ) -> None:
        self._session = session
        self._repo = ThesisRepository(session)
        self._quote_service = quote_service
        self._replay_agent = replay_agent

    async def record_execution_signal(
        self,
        *,
        user_id: str,
        ticker: str,
        action: str,
        source: str = "discord_reaction",
        source_ref: str | None = None,
    ) -> DecisionLog | None:
        """Lightweight entry point for reaction-based execution signals.

        Accepts action strings from external callers (bot, Discord reactions)
        without requiring thesis_id. Resolves the active thesis for
        (user_id, ticker) internally, then delegates to log_decision().

        Returns None (non-fatal) when:
          - action string is not in _EXECUTION_ACTION_MAP, OR
          - no active thesis exists for this user + ticker.

        Caller (bot segment) should handle None gracefully — it means the
        reaction was noted but no decision log was created.

        source: string label for the originating system (e.g. 'discord_reaction').
        source_ref: idempotency key from the source system (e.g. "discord:<message_id>").
            A second signal with the same (user_id, source_ref, action) returns the
            existing DecisionLog instead of appending another one (A-23).
        """
        action_lower = action.lower().strip()
        decision_type = _EXECUTION_ACTION_MAP.get(action_lower)
        if decision_type is None:
            logger.debug(
                "decision_service.record_execution_signal.unknown_action",
                user_id=user_id,
                ticker=ticker,
                action=action,
            )
            return None

        ticker = ticker.upper().strip()
        thesis = await self._repo.get_active_by_user_and_ticker(user_id=user_id, ticker=ticker)
        if thesis is None:
            logger.info(
                "decision_service.record_execution_signal.no_active_thesis",
                user_id=user_id,
                ticker=ticker,
                action=action,
                source=source,
            )
            return None

        if source_ref:
            existing = await self._find_by_source_ref(user_id, source_ref, decision_type)
            if existing is not None:
                logger.info(
                    "decision_service.record_execution_signal.duplicate",
                    decision_id=existing.id,
                    source=source,
                    source_ref=source_ref,
                )
                return existing

        rationale = f"Confirmed via {source}"
        if source_ref:
            rationale += f" (ref={source_ref})"

        try:
            return await self.log_decision(
                thesis_id=thesis.id,
                user_id=user_id,
                decision_type=decision_type,
                rationale=rationale,
                active_signal=source,
                source_ref=source_ref,
            )
        except IntegrityError:
            # A concurrent identical signal won the unique (user_id, source_ref, type).
            await self._session.rollback()
            if source_ref is None:
                raise
            existing = await self._find_by_source_ref(user_id, source_ref, decision_type)
            if existing is None:
                raise
            return existing

    async def _find_by_source_ref(
        self, user_id: str, source_ref: str, decision_type: str
    ) -> DecisionLog | None:
        stmt = select(DecisionLog).where(
            DecisionLog.user_id == user_id,
            DecisionLog.source_ref == source_ref,
            DecisionLog.decision_type == DecisionType(decision_type),
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def log_pretrade_advice(
        self,
        *,
        user_id: str,
        ticker: str,
        verdict: str,
        confidence: float,
        rationale: str,
        price_at_decision: float | None = None,
        review_horizon_days: int = _DEFAULT_REVIEW_HORIZON_DAYS,
        intended_action: str | None = None,
        proceed: bool | None = None,
    ) -> DecisionLog:
        """Persist an AI pre-trade advisory verdict as an auditable DecisionLog.

        intended_action / proceed (P2b): lệnh nhà đầu tư hỏi và AI có khuyến nghị
        thực hiện không — nền cho rule adherence theo từng lệnh (thay verdict).

        Owner: thesis segment (same aggregate as execution decisions).

        Closes the last gap in the learning loop: until now /pretrade output
        was fire-and-forget, so when AI said AVOID and the user bought anyway
        (and lost), nothing recorded it. With this row, OutcomeFiller and
        DecisionReplay evaluate the advice exactly like a real decision — except
        Base rate cards (``verdict == CARD_ADVICE_SIGNAL``), which make no prediction
        and are never scored or replayed.

        Links the active thesis for (user_id, ticker) when one exists;
        thesis_id stays NULL otherwise (the most common /pretrade usage).
        """
        ticker = ticker.upper().strip()
        thesis = await self._repo.get_active_by_user_and_ticker(user_id=user_id, ticker=ticker)

        thesis_score = self._infer_current_thesis_score(thesis) if thesis else None
        thesis_health_score = self._infer_current_health_score(thesis) if thesis else None

        row = DecisionLog(
            thesis_id=thesis.id if thesis else None,
            user_id=user_id,
            ticker=ticker,
            decision_type="PRETRADE_ADVICE",
            decision_at=datetime.now(UTC),
            price_at_decision=price_at_decision,
            thesis_score_at_decision=thesis_score,
            thesis_health_score_at_decision=thesis_health_score,
            active_signal=verdict,
            rationale=rationale,
            review_horizon_days=review_horizon_days,
            advice_action=(intended_action or "").upper().strip() or None,
            advice_proceed=proceed,
        )
        self._session.add(row)
        await self._session.flush()
        await self._session.refresh(row)
        logger.info(
            "decision.pretrade_advice_logged",
            decision_id=row.id,
            user_id=user_id,
            ticker=ticker,
            verdict=verdict,
            confidence=confidence,
            thesis_id=thesis.id if thesis else None,
        )
        return row

    async def reconcile_pretrade_with_action(
        self,
        *,
        user_id: str,
        ticker: str,
        action_type: str,
        action_at: datetime | None = None,
        window_days: int = _PRETRADE_ADHERENCE_WINDOW_DAYS,
        advice_id: int | None = None,
    ) -> DecisionLog | None:
        """Nối hành động thật với PRETRADE_ADVICE: đúng advice_id (P2b) hoặc gần nhất
        trong cửa sổ (fallback cho /buy /sell Discord không biết advice).

        Owner: thesis (rule "user có nghe AI không" là thesis scoring concern).

        Rule adherence:
          - Advice có advice_action + advice_proceed (từ P1/P2b):
              proceed = true  → followed khi user làm đúng lệnh đã hỏi, ignored nếu khác
              proceed = false → followed khi user KHÔNG làm lệnh đó (kể cả HOLD), ignored nếu vẫn làm
            BUY/ADD gộp thành BUY, SELL/REDUCE gộp thành SELL.
          - Advice cũ (không có advice_proceed) — rule verdict:
              BUY + BULLISH → followed   BUY + BEARISH → ignored
              SELL + BEARISH → followed  SELL + BULLISH → ignored
              NEUTRAL / không rõ → ignored

        Trả về row advice đã cập nhật, hoặc None nếu không có advice.
        Caller (core.UserActionFeedbackListener) publish PretradeAdviceReconciledEvent
        → ai.memory ledger. Không raise ra ngoài cho lỗi dữ liệu; caller quản lý commit.
        """
        action = _normalize_user_action(action_type)
        if action is None:
            return None
        ticker = ticker.upper().strip()
        action_at = action_at or datetime.now(UTC)

        advice: DecisionLog | None
        if advice_id is not None:
            advice = await self._session.get(DecisionLog, int(advice_id))
            if (
                advice is None
                or str(advice.user_id) != str(user_id)
                or str(advice.decision_type)
                not in ("PRETRADE_ADVICE", "DecisionType.PRETRADE_ADVICE")
            ):
                logger.warning(
                    "decision.pretrade_adherence_bad_advice_id",
                    advice_id=advice_id,
                    user_id=user_id,
                )
                return None
            if advice.adherence is not None:
                return advice  # đã reconcile — idempotent
        else:
            if action == "HOLD":
                return None  # HOLD chỉ có nghĩa khi nhà đầu tư trỏ đúng lời khuyên
            since = action_at - timedelta(days=window_days)
            stmt = (
                select(DecisionLog)
                .where(
                    DecisionLog.user_id == str(user_id),
                    DecisionLog.ticker == ticker,
                    DecisionLog.decision_type == "PRETRADE_ADVICE",
                    DecisionLog.adherence.is_(None),
                    DecisionLog.decision_at >= since,
                    DecisionLog.decision_at <= action_at,
                )
                .order_by(DecisionLog.decision_at.desc(), DecisionLog.id.desc())
                .limit(1)
            )
            advice = (await self._session.execute(stmt)).scalar_one_or_none()
            if advice is None:
                return None

        signal = (advice.active_signal or "").upper()
        followed = _adherence_followed(
            action=action,
            advice_action=_normalize_user_action(advice.advice_action or ""),
            advice_proceed=advice.advice_proceed,
            verdict=signal,
        )
        advice.adherence = ADHERENCE_FOLLOWED if followed else ADHERENCE_IGNORED
        advice.adherence_action_at = action_at
        await self._session.flush()
        logger.info(
            "decision.pretrade_adherence_reconciled",
            decision_id=advice.id,
            user_id=user_id,
            ticker=ticker,
            action=action,
            advice_verdict=signal,
            adherence=advice.adherence,
        )
        return advice

    async def log_decision(
        self,
        *,
        thesis_id: int | None,
        user_id: str,
        decision_type: str,
        rationale: str,
        ticker: str | None = None,
        execution_price: float | None = None,
        quantity: int | None = None,
        brief_summary: str | None = None,
        active_signal: str | None = None,
        review_horizon_days: int = _DEFAULT_REVIEW_HORIZON_DAYS,
        advice_id: int | None = None,
        source_ref: str | None = None,
    ) -> DecisionLog:
        """Persist one immutable decision with frozen context at decision time.

        advice_id (P2b): PRETRADE_ADVICE nhà đầu tư đã xem trước khi quyết định —
            lưu vào row và reconcile adherence cho đúng lời khuyên đó (followed/ignored).
            advice không thuộc user / không phải PRETRADE_ADVICE → ValueError.

        execution_price: actual fill price supplied by the user ("Giá thực hiện").
            If provided, stored as price_at_decision directly.
            If omitted, live quote from quote_service is used as fallback.
        quantity: number of shares traded — stored as context, not used in PnL calc.
        thesis_id: optional từ P2a — quyết định không gắn thesis (mã chưa có thesis,
            giao dịch ngoài kế hoạch) vẫn phải ghi được để Replay/AccuracyProjection
            nhìn thấy. Khi None bắt buộc có ticker; score/health để None.
        """
        decision_type = decision_type.upper().strip()
        if decision_type not in _VALID_DECISION_TYPES:
            raise ValueError(f"Unsupported decision_type={decision_type}")
        if decision_type == "PRETRADE_ADVICE":
            raise ValueError(
                "PRETRADE_ADVICE must go through log_pretrade_advice() "
                "(thesis may not exist yet at pre-trade time)"
            )

        thesis: Thesis | None = None
        if thesis_id is not None:
            thesis = await self._repo.get_by_id(thesis_id)
            if thesis is None:
                raise ValueError(f"Thesis #{thesis_id} not found")
            if str(thesis.user_id) != str(user_id):
                raise PermissionError(f"Thesis #{thesis_id} does not belong to this user")
            resolved_ticker = thesis.ticker
        else:
            resolved_ticker = (ticker or "").upper().strip()
            if not resolved_ticker:
                raise ValueError("ticker is required when thesis_id is not provided")

        # execution_price takes priority; fall back to live quote
        current_price: float | None
        if execution_price is not None:
            current_price = float(execution_price)
        else:
            current_price = await self._safe_get_current_price(resolved_ticker)

        thesis_score = self._infer_current_thesis_score(thesis) if thesis else None
        thesis_health_score = self._infer_current_health_score(thesis) if thesis else None

        advice: DecisionLog | None = None
        if advice_id is not None:
            advice = await self._session.get(DecisionLog, int(advice_id))
            if (
                advice is None
                or str(advice.user_id) != str(user_id)
                or str(advice.decision_type) != "PRETRADE_ADVICE"
            ):
                raise ValueError(f"advice_id={advice_id} không phải lời khuyên pretrade của bạn")
            if advice.ticker != resolved_ticker:
                raise ValueError(
                    f"advice_id={advice_id} là của mã {advice.ticker}, không phải {resolved_ticker}"
                )

        row = DecisionLog(
            thesis_id=thesis.id if thesis else None,
            user_id=user_id,
            ticker=resolved_ticker,
            decision_type=decision_type,
            decision_at=datetime.now(UTC),
            price_at_decision=current_price,
            quantity=quantity,
            thesis_score_at_decision=thesis_score,
            thesis_health_score_at_decision=thesis_health_score,
            active_signal=active_signal,
            brief_summary=brief_summary,
            rationale=rationale,
            review_horizon_days=review_horizon_days,
            advice_id=advice.id if advice else None,
            source_ref=source_ref,
        )
        self._session.add(row)
        await self._session.flush()
        if advice is not None:
            await self.reconcile_pretrade_with_action(
                user_id=user_id,
                ticker=resolved_ticker,
                action_type=decision_type,
                action_at=row.decision_at,
                advice_id=advice.id,
            )
        await self._session.commit()
        await self._session.refresh(row)
        logger.info(
            "decision.logged",
            decision_id=row.id,
            thesis_id=row.thesis_id,
            ticker=resolved_ticker,
            decision_type=decision_type,
            price_at_decision=current_price,
            quantity=quantity,
        )
        return row

    async def list_decisions(
        self,
        user_id: str,
        *,
        evaluated_only: bool = False,
        ticker: str | None = None,
        limit: int = 50,
    ) -> list[DecisionLog]:
        """List decision logs for a user, newest first."""
        limit = min(max(limit, 1), 200)
        stmt = (
            select(DecisionLog)
            .where(DecisionLog.user_id == user_id)
            .order_by(DecisionLog.decision_at.desc())
            .limit(limit)
        )
        if evaluated_only:
            stmt = stmt.where(DecisionLog.outcome_evaluated_at.is_not(None))
        if ticker:
            stmt = stmt.where(DecisionLog.ticker == ticker.upper().strip())
        rows = (await self._session.execute(stmt)).scalars().all()
        return list(rows)

    async def list_lessons(
        self,
        user_id: str,
        *,
        ticker: str | None = None,
        limit: int = 20,
    ) -> list[DecisionLog]:
        """Return decisions that have an AI-generated key_lesson, newest first."""
        limit = min(max(limit, 1), 50)
        stmt = (
            select(DecisionLog)
            .where(
                DecisionLog.user_id == user_id,
                DecisionLog.key_lesson.is_not(None),
            )
            .order_by(DecisionLog.decision_at.desc())
            .limit(limit)
        )
        if ticker:
            stmt = stmt.where(DecisionLog.ticker == ticker.upper().strip())
        rows = (await self._session.execute(stmt)).scalars().all()
        return list(rows)

    async def claim_pending_replays(self, *, limit: int = REPLAY_BATCH_LIMIT) -> list[DecisionLog]:
        """Claim decisions whose AI lesson is still owed; commit the claim.

        A row is owed a lesson when ``lesson_status`` is ``pending`` (or ``running``
        with a claim older than ``_REPLAY_CLAIM_STALE`` — the previous worker died)
        and either its outcome is already evaluated (the 15:05 outcome filler does
        most of them) or its review horizon has elapsed.

        PostgreSQL: ``FOR UPDATE SKIP LOCKED`` so a concurrent run (cron + manual
        trigger, two processes) never claims the same row; the claim is committed
        before any AI call, so a second run sees ``running`` and skips it. SQLite
        (tests) ignores the lock clause. Oldest first; at most ``limit`` rows per
        run as an AI cost guard.
        """
        now = datetime.now(UTC)
        stale_before = now - _REPLAY_CLAIM_STALE
        stmt = (
            select(DecisionLog)
            .where(
                or_(
                    DecisionLog.lesson_status == LESSON_PENDING,
                    and_(
                        DecisionLog.lesson_status == LESSON_RUNNING,
                        or_(
                            DecisionLog.lesson_claimed_at.is_(None),
                            DecisionLog.lesson_claimed_at < stale_before,
                        ),
                    ),
                )
            )
            # Base rate cards make no prediction: no outcome, so no lesson to replay.
            .where(
                or_(
                    DecisionLog.active_signal.is_(None),
                    DecisionLog.active_signal != CARD_ADVICE_SIGNAL,
                )
            )
            .order_by(DecisionLog.decision_at.asc(), DecisionLog.id.asc())
            .with_for_update(skip_locked=True)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        # Horizon filter in Python (per-row review_horizon_days, portable across
        # SQLite and PostgreSQL without interval arithmetic).
        claimed = [
            row
            for row in rows
            if row.outcome_evaluated_at is not None
            or (
                row.decision_at is not None
                and _aware(row.decision_at) + timedelta(days=row.review_horizon_days) <= now
            )
        ][:limit]
        for row in claimed:
            row.lesson_status = LESSON_RUNNING
            row.lesson_claimed_at = now
        await self._session.commit()
        return claimed

    @property
    def has_replay_agent(self) -> bool:
        return self._replay_agent is not None

    async def is_outcome_evaluated(self, decision_id: int) -> bool:
        row = await self._get_decision_or_raise(decision_id)
        return row.outcome_evaluated_at is not None

    async def release_replay_claim(self, decision_id: int, *, ai_failed: bool) -> str:
        """Return a claimed row to the queue (or give up after the max attempts).

        ``ai_failed`` counts one AI attempt; a non-AI failure (no price yet, agent
        not configured) only releases the claim. Returns the new status.
        """
        row = await self._get_decision_or_raise(decision_id)
        if ai_failed:
            row.lesson_attempts = (row.lesson_attempts or 0) + 1
        row.lesson_status = (
            LESSON_FAILED if row.lesson_attempts >= REPLAY_MAX_ATTEMPTS else LESSON_PENDING
        )
        row.lesson_claimed_at = None
        await self._session.commit()
        logger.info(
            "decision.lesson_released",
            decision_id=decision_id,
            status=row.lesson_status,
            attempts=row.lesson_attempts,
        )
        return row.lesson_status

    async def evaluate_outcome(self, decision_id: int) -> DecisionLog:
        """Fill realized outcome fields for one decision.

        outcome_pnl_pct represents price movement % from price_at_decision
        to outcome_price over the review horizon. Verdict semantics differ
        per decision_type — see _infer_outcome_verdict().

        Raises ValueError if:
          - Current price cannot be fetched (quote_service unavailable).
          - price_at_decision is None (quote_service was None at log time
            and execution_price was not provided by the user).
          - price_at_decision is zero (corrupt row).
          - The row is a Base rate card (``CARD_ADVICE_SIGNAL``): it made no prediction,
            so there is nothing to score (keeps it out of the advice hit rate).
        """
        row = await self._get_decision_or_raise(decision_id)
        if row.active_signal == CARD_ADVICE_SIGNAL:
            raise ValueError(
                f"Decision #{decision_id} is a Base rate card: no prediction to score."
            )
        outcome_price = await self._safe_get_current_price(row.ticker)

        if outcome_price is None:
            raise ValueError(
                f"Cannot evaluate outcome for decision #{decision_id} "
                f"(ticker={row.ticker}, type={row.decision_type}): "
                "failed to fetch current price from quote_service."
            )
        if row.price_at_decision is None:
            raise ValueError(
                f"Cannot evaluate outcome for decision #{decision_id} "
                f"(ticker={row.ticker}, type={row.decision_type}): "
                "price_at_decision is NULL — execution_price was not provided "
                "and quote_service was unavailable at log time."
            )
        if row.price_at_decision == 0:
            raise ValueError(
                f"Cannot evaluate outcome for decision #{decision_id} "
                f"(ticker={row.ticker}, type={row.decision_type}): "
                "price_at_decision=0 is invalid (corrupt row)."
            )

        pnl_pct = (outcome_price - row.price_at_decision) / row.price_at_decision * 100
        verdict = self._infer_outcome_verdict(
            row.decision_type, pnl_pct, active_signal=row.active_signal
        )

        row.outcome_price = outcome_price
        row.outcome_pnl_pct = pnl_pct
        row.outcome_evaluated_at = datetime.now(UTC)
        row.outcome_verdict = OutcomeVerdict(verdict)
        await self._session.commit()
        await self._session.refresh(row)
        logger.info(
            "decision.outcome_evaluated",
            decision_id=row.id,
            ticker=row.ticker,
            decision_type=row.decision_type,
            price_at_decision=row.price_at_decision,
            outcome_price=outcome_price,
            pnl_pct=pnl_pct,
            verdict=verdict,
        )
        return row

    async def analyze_decision(self, decision_id: int) -> DecisionReplayEnvelope:
        """Run AI replay analysis after outcome is evaluated."""
        row = await self._get_decision_or_raise(decision_id)
        if row.outcome_evaluated_at is None:
            raise ValueError("Decision outcome not evaluated yet")

        if self._replay_agent is None:
            return DecisionReplayEnvelope(
                decision_id=row.id,
                ticker=row.ticker,
                outcome_verdict=str(row.outcome_verdict) if row.outcome_verdict else None,
                replay=None,
                decision_type=str(row.decision_type) if row.decision_type else None,
                outcome_pnl_pct=row.outcome_pnl_pct,
            )

        ctx = ReplayContext(
            decision_id=row.id,
            thesis_id=row.thesis_id,
            ticker=row.ticker,
            decision_type=row.decision_type,
            decision_at=row.decision_at.isoformat(),
            rationale=row.rationale,
            price_at_decision=row.price_at_decision,
            thesis_score_at_decision=row.thesis_score_at_decision,
            thesis_health_score_at_decision=row.thesis_health_score_at_decision,
            active_signal=row.active_signal,
            brief_summary=row.brief_summary,
            outcome_price=row.outcome_price,
            outcome_pnl_pct=row.outcome_pnl_pct,
            outcome_horizon_days=row.review_horizon_days,
            outcome_verdict_hint=row.outcome_verdict,
        )
        replay = await self._replay_agent.analyze(
            ctx,
            session=self._session,
            user_id=str(row.user_id),
            trigger="decision_replay",
        )
        return DecisionReplayEnvelope(
            decision_id=row.id,
            ticker=row.ticker,
            outcome_verdict=str(row.outcome_verdict) if row.outcome_verdict else None,
            replay=replay,
            decision_type=str(row.decision_type) if row.decision_type else None,
            outcome_pnl_pct=row.outcome_pnl_pct,
        )

    async def persist_lesson(
        self,
        decision_id: int,
        *,
        key_lesson: str | None,
        pattern_detected: str | None,
    ) -> DecisionLog:
        """Write AI-generated lesson and pattern back to DecisionLog."""
        row = await self._get_decision_or_raise(decision_id)
        updated = False
        # The AI answered: the lesson is settled even if both fields are empty.
        row.lesson_status = LESSON_DONE
        row.lesson_claimed_at = None
        row.lesson_attempts = (row.lesson_attempts or 0) + 1

        if key_lesson is not None:
            row.key_lesson = key_lesson
            updated = True

        if pattern_detected is not None:
            row.pattern_detected = pattern_detected
            updated = True

        await self._session.commit()
        await self._session.refresh(row)
        if updated:
            logger.info(
                "decision.lesson_persisted",
                decision_id=row.id,
                ticker=row.ticker,
                has_lesson=key_lesson is not None,
                has_pattern=pattern_detected is not None,
            )
        else:
            logger.debug(
                "decision.lesson_persist_skipped",
                decision_id=decision_id,
                reason="both key_lesson and pattern_detected are None",
            )

        return row

    async def replay_decision(
        self,
        decision_id: int,
        user_id: str,
    ) -> DecisionReplayEnvelope:
        """Load, ownership-check, evaluate if needed, analyze, persist lesson."""
        row = await self._get_decision_or_raise(decision_id)
        if str(row.user_id) != str(user_id):
            raise DecisionNotFoundError(
                f"Decision #{decision_id} not found or does not belong to this user."
            )

        if row.outcome_evaluated_at is None:
            await self.evaluate_outcome(decision_id)

        envelope = await self.analyze_decision(decision_id)

        if envelope.replay is not None:
            await self.persist_lesson(
                decision_id,
                key_lesson=getattr(envelope.replay, "key_lesson", None),
                pattern_detected=getattr(envelope.replay, "pattern_detected", None),
            )
            if getattr(envelope.replay, "key_lesson", None) and row.thesis_id:
                await self._maybe_request_thesis_review(row.thesis_id, row.ticker)

        return envelope

    async def _maybe_request_thesis_review(
        self,
        thesis_id: int,
        ticker: str,
    ) -> None:
        """Publish ThesisReviewRequestedEvent after a lesson is persisted."""
        try:
            thesis = await self._repo.get_by_id(thesis_id)
            if thesis is None or thesis.status != "active":
                logger.info(
                    "decision_service.skip_thesis_review_request",
                    thesis_id=thesis_id,
                    reason="not_active_or_not_found",
                    status=str(thesis.status) if thesis else "not_found",
                )
                return

            from src.platform.event_bus import get_event_bus
            from src.platform.events import ThesisReviewRequestedEvent

            await get_event_bus().publish(
                ThesisReviewRequestedEvent(
                    thesis_id=str(thesis_id),
                    symbol=ticker,
                    reason="lesson_from_replay",
                )
            )
            logger.info(
                "decision_service.thesis_review_requested_after_lesson",
                thesis_id=thesis_id,
                ticker=ticker,
            )
        except Exception as exc:
            logger.warning(
                "decision_service.thesis_review_request_failed",
                thesis_id=thesis_id,
                ticker=ticker,
                error=str(exc),
            )

    async def _get_decision_or_raise(self, decision_id: int) -> DecisionLog:
        stmt = select(DecisionLog).where(DecisionLog.id == decision_id)
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise ValueError(f"DecisionLog {decision_id} not found")
        return row

    async def _safe_get_current_price(self, ticker: str) -> float | None:
        if self._quote_service is None:
            return None
        try:
            quote = await self._quote_service.get_quote(ticker)
            return float(quote.price)
        except Exception as exc:
            logger.warning("decision.price_lookup_failed", ticker=ticker, error=str(exc))
            return None

    def _infer_current_thesis_score(self, thesis: Thesis) -> float | None:
        """Freeze latest thesis score (composite AI score) at decision time.

        Reads ThesisSnapshot.score — the overall thesis quality score
        written by review_service after each ThesisReview.
        """
        if not thesis.snapshots:
            return None
        latest = max(thesis.snapshots, key=lambda s: s.snapshotted_at)
        return float(latest.score) if latest.score is not None else None

    def _infer_current_health_score(self, thesis: Thesis) -> int | None:
        """Freeze latest thesis health (conviction) at decision time as int 0–100.

        Reads ThesisSnapshot.conviction_score (float 0.0–1.0) — the AI's
        confidence that the thesis is still valid, written by review_service
        after each ThesisReview. Scaled x100 to int to match the Integer
        column contract of thesis_health_score_at_decision.

        Fallback chain:
          1. Latest snapshot with conviction_score not None → int(v * 100), clamped 0–100.
          2. No snapshots or conviction_score is None → None (stored as NULL).

        This is intentionally different from _infer_current_thesis_score(),
        which reads .score (composite quality). Together they give ReplayAgent
        two independent signals: raw thesis quality vs AI conviction.
        """
        if not thesis.snapshots:
            return None
        latest = max(thesis.snapshots, key=lambda s: s.snapshotted_at)
        if latest.conviction_score is None:
            return None
        return max(0, min(100, int(round(latest.conviction_score * 100))))

    def _infer_outcome_verdict(
        self,
        decision_type: str,
        pnl_pct: float,
        *,
        active_signal: str | None = None,
    ) -> str:
        """Map price movement % to an outcome verdict given the decision type.

        Semantics per type:
          BUY / ADD / HOLD: bullish bias — price rising confirms the call.
            >= +_VERDICT_THRESHOLD_PCT  → CORRECT
            <= -_VERDICT_THRESHOLD_PCT  → INCORRECT
            in between              → MIXED

          SELL / REDUCE: bearish/exit bias — price falling confirms the call.
            <= -_VERDICT_THRESHOLD_PCT  → CORRECT
            >= +_VERDICT_THRESHOLD_PCT  → INCORRECT
            in between              → MIXED

        HOLD is treated identically to BUY: holding a position implies the
        investor expected the price to hold or rise. A significant decline
        means the hold decision was wrong.
        """
        t = _VERDICT_THRESHOLD_PCT

        # Wave 1: PRETRADE_ADVICE — judge the price move against the AI's
        # directional view stored in active_signal ("BULLISH"/"BEARISH").
        if decision_type == "PRETRADE_ADVICE":
            signal = (active_signal or "").upper()
            if signal == "BEARISH":
                if pnl_pct <= -t:
                    return "CORRECT"
                if pnl_pct >= t:
                    return "INCORRECT"
                return "MIXED"
            # "BULLISH" and neutral/unknown share the bullish-bias rule
            # (neutral advice that precedes a crash was still bad advice).
            if pnl_pct >= t:
                return "CORRECT"
            if pnl_pct <= -t:
                return "INCORRECT"
            return "MIXED"

        if decision_type in {"BUY", "ADD", "HOLD"}:
            if pnl_pct >= t:
                return "CORRECT"
            if pnl_pct <= -t:
                return "INCORRECT"
            return "MIXED"

        if decision_type in {"SELL", "REDUCE"}:
            if pnl_pct <= -t:
                return "CORRECT"
            if pnl_pct >= t:
                return "INCORRECT"
            return "MIXED"

        # Safety fallback for any future decision_type extension.
        return "MIXED"
