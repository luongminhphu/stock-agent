"""Scheduled memory jobs (owner: ai.memory). The bot only registers the times.

Each function returns ``False`` when the job is not configured (no
scheduler_user_id → bootstrap did not build the service) and ``True`` once it
ran. Errors propagate to the caller (the bot task wrapped by ``@guarded``),
which records them in the scheduler monitor.

Log event names keep their historical ``scheduler.*`` prefix so dashboards and
alerts built on them keep working.
"""

from __future__ import annotations

from src.platform.db import AsyncSessionLocal
from src.platform.logging import get_logger

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# investor_profile.snapshot (08:20 ICT)
# ---------------------------------------------------------------------------


async def build_investor_profile_snapshot() -> bool:
    """Build and persist today's InvestorProfileSnapshot (pure aggregation, no AI)."""
    from src.platform.bootstrap import get_investor_profile_service  # noqa: PLC0415

    result = get_investor_profile_service()
    if result is None:
        logger.warning(
            "scheduler.investor_profile.skipped",
            reason="investor_profile_service not initialised — scheduler_user_id not set",
        )
        return False

    svc_class, user_id = result
    async with AsyncSessionLocal() as session:
        svc = svc_class(session)
        snapshot = await svc.build_snapshot(user_id=user_id)
        await session.commit()

    logger.info(
        "scheduler.investor_profile.snapshot_built",
        user_id=user_id,
        active_thesis_count=snapshot.active_thesis_count,
        win_rate_30d=snapshot.win_rate_30d,
        avg_hold_days=snapshot.avg_hold_days,
    )
    return True


# ---------------------------------------------------------------------------
# memory.consolidate (Sunday 09:00 ICT)
# ---------------------------------------------------------------------------


async def consolidate_memory() -> bool:
    """Distil the past week's episodic logs into a MemorySnapshot.

    MemoryConsolidator handles its own commit. A ``None`` snapshot (fewer than
    3 episodes, or an AI/DB error handled inside) still counts as a run.
    """
    from src.platform.bootstrap import get_memory_consolidator  # noqa: PLC0415

    consolidator = get_memory_consolidator()
    if consolidator is None:
        logger.warning(
            "scheduler.memory_consolidator.skipped",
            reason="MemoryConsolidator not initialised — scheduler_user_id not set",
        )
        return False

    async with AsyncSessionLocal() as session:
        snapshot = await consolidator.run(session)

    if snapshot is not None:
        logger.info(
            "scheduler.memory_consolidator.done",
            snapshot_id=snapshot.id,
            episode_count=snapshot.episode_count,
        )
    return True
