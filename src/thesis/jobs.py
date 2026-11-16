"""Scheduled thesis jobs (owner: thesis). The bot only registers the times.

Each function opens its own session, runs the use-case and commits. Errors
propagate to the caller (the bot task wrapped by ``@guarded``), which records
them in the scheduler monitor. Discord delivery stays in the bot adapter.

Log event names keep their historical ``scheduler.*`` prefix so dashboards and
alerts built on them keep working.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from src.platform.db import AsyncSessionLocal
from src.platform.logging import get_logger

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# thesis.maintenance (08:30 ICT)
# ---------------------------------------------------------------------------


async def expire_overdue_catalysts(user_id: str) -> int:
    """Auto-expire overdue catalysts (no AI, no token cost). Returns the count."""
    from src.thesis.component_service import ComponentService  # noqa: PLC0415

    async with AsyncSessionLocal() as session:
        svc = ComponentService(session)
        expired_count = await svc.auto_expire_overdue_catalysts(user_id)
        await session.commit()
    logger.info(
        "scheduler.thesis_maintenance.expire_done",
        expired_count=expired_count,
    )
    return expired_count


# ---------------------------------------------------------------------------
# decision.outcome_fill (15:05 ICT)
# ---------------------------------------------------------------------------


async def fill_decision_outcomes(user_id: str) -> int:
    """Fill DecisionLog outcome fields whose review horizon has passed (silent job)."""
    from src.platform.bootstrap import get_quote_service  # noqa: PLC0415
    from src.thesis.outcome_filler_service import OutcomeFillerService  # noqa: PLC0415

    async with AsyncSessionLocal() as session:
        svc = OutcomeFillerService(
            session=session,
            quote_service=get_quote_service(),
        )
        filled_count = await svc.fill_pending_outcomes(user_id=user_id)
        await session.commit()

    logger.info(
        "scheduler.outcome_filler.done",
        user_id=user_id,
        filled_count=filled_count,
    )
    return filled_count


# ---------------------------------------------------------------------------
# decision.replay (15:15 ICT)
# ---------------------------------------------------------------------------


async def run_decision_replay() -> list[Any]:
    """Replay decisions that reached their horizon; returns the replay envelopes."""
    from src.platform.bootstrap import get_quote_service, get_replay_agent  # noqa: PLC0415
    from src.thesis.decision_replay_scheduler import DecisionReplayScheduler  # noqa: PLC0415
    from src.thesis.decision_service import DecisionService  # noqa: PLC0415

    # Previously the bot called get_replay_agent().run(user_id=..., session=...) — a
    # method that does not exist, so the nightly job always failed. The orchestration
    # lives in thesis.
    async with AsyncSessionLocal() as session:
        svc = DecisionService(
            session=session,
            quote_service=get_quote_service(),
            replay_agent=get_replay_agent(),
        )
        replay_result = await DecisionReplayScheduler(svc).run_pending()
        await session.commit()
    return replay_result


# ---------------------------------------------------------------------------
# plan.check (15:30 ICT)
# ---------------------------------------------------------------------------


async def run_plan_check(user_id: str, today: dt.date) -> list[Any]:
    """Check every open holding plan against reconciled closes; returns light changes."""
    from src.market.baserate import BaseRateService  # noqa: PLC0415
    from src.platform.bootstrap import get_ohlcv_service, get_quote_service  # noqa: PLC0415
    from src.thesis.plan_service import PlanCheckService  # noqa: PLC0415

    baserate = BaseRateService(get_ohlcv_service())

    async def state(ticker: str) -> dict[str, str] | None:
        rep = await baserate.analyze(ticker)
        return dict(rep.state) or None

    async with AsyncSessionLocal() as session:
        changes = await PlanCheckService(session, get_quote_service(), state).run(today, user_id)
        await session.commit()
    logger.info("scheduler.plan_check.done", changed=len(changes))
    return changes
