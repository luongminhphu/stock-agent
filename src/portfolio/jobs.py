"""Scheduled portfolio jobs (owner: portfolio). The bot only registers the times.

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
# portfolio_snapshot.morning (08:15 ICT)
# ---------------------------------------------------------------------------


async def request_portfolio_snapshot(user_id: str, phase: str) -> None:
    """Emit PortfolioSnapshotRequestedEvent.

    portfolio.PortfolioSnapshotListener (subscribed at bootstrap) handles the rest:
    PnlService.get_portfolio_pnl() → build enriched snapshot → PortfolioSnapshotReadyEvent.
    """
    from src.platform.event_bus import get_event_bus  # noqa: PLC0415
    from src.platform.events import PortfolioSnapshotRequestedEvent  # noqa: PLC0415

    bus = get_event_bus()
    await bus.publish(
        PortfolioSnapshotRequestedEvent(
            user_id=user_id,
            phase=phase,
            triggered_by="scheduler",
        )
    )
    logger.info("scheduler.portfolio_snapshot.event_emitted", phase=phase, user_id=user_id)


# ---------------------------------------------------------------------------
# portfolio.eod_snapshot (15:20 ICT)
# ---------------------------------------------------------------------------


async def has_eod_snapshot(user_id: str, day: dt.date) -> bool:
    """True when an EOD snapshot was already written for ``day``."""
    from src.portfolio.repository import PortfolioRepository  # noqa: PLC0415

    async with AsyncSessionLocal() as session:
        return await PortfolioRepository(session).has_snapshot_for_date(user_id, day)


async def record_eod_snapshot(user_id: str) -> Any:
    """Write the EOD P&L snapshot for all open positions; returns the service result."""
    from src.platform.bootstrap import get_quote_service  # noqa: PLC0415
    from src.portfolio.eod_snapshot_service import EodSnapshotService  # noqa: PLC0415

    async with AsyncSessionLocal() as session:
        svc = EodSnapshotService(
            session=session,
            quote_service=get_quote_service(),
        )
        result = await svc.record_eod_snapshot(user_id=user_id)

    logger.info(
        "scheduler.eod_portfolio_snapshot.done",
        user_id=user_id,
        written=result.written,
        skipped=result.skipped,
        errors=list(result.errors.keys()),
    )
    return result


# ---------------------------------------------------------------------------
# deriv.sim (every 5 min in derivatives session)
# ---------------------------------------------------------------------------


def build_derivatives_service() -> Any:
    """DerivativesService wired with the shared OHLCV service and the quote source."""
    from src.market.adapters.factory import build_derivative_quote_source  # noqa: PLC0415
    from src.market.derivatives import DerivativesService  # noqa: PLC0415
    from src.platform.bootstrap import get_ohlcv_service  # noqa: PLC0415

    return DerivativesService(get_ohlcv_service(), build_derivative_quote_source())


async def run_deriv_sim_tick(
    derivatives: Any, now_utc: dt.datetime, today_ict: dt.date
) -> dict[str, list[Any]]:
    """One simulation tick for every active user; returns {user_id: primary-book events}."""
    from src.portfolio.deriv_sim_service import DerivSimService  # noqa: PLC0415

    out: dict[str, list[Any]] = {}
    async with AsyncSessionLocal() as session:
        svc = DerivSimService(session, derivatives)
        for uid in await svc.active_user_ids():
            events = await svc.run_tick(uid, now_utc, today_ict)
            out[uid] = [e for e in events if e.primary]
        await session.commit()
    return out
