"""PortfolioThesisLookup — thesis-side adapter for ``portfolio.ports.ThesisLookup``.

Owner: thesis segment.
Consumer: portfolio services (PnlService, PortfolioService, TradeUseCase,
PositionSizingService), wired through ``platform.bootstrap.get_thesis_lookup``.

portfolio may not import thesis (contract ``portfolio-independent``), so every
thesis read/write portfolio needs lives here. Queries are the same ones portfolio
used to run inline; all of them use the caller's session and never commit.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.platform.logging import get_logger
from src.portfolio.ports import ActiveThesisRef
from src.thesis.decision_service import DecisionService
from src.thesis.models import Thesis
from src.thesis.repository import ThesisRepository

logger = get_logger(__name__)


class PortfolioThesisLookup:
    """Stateless; safe to share as a singleton."""

    async def get_status(self, session: AsyncSession, thesis_id: int) -> str | None:
        thesis_row = await session.get(Thesis, thesis_id)
        if thesis_row is None:
            return None
        return str(thesis_row.status.value)

    async def get_active(
        self, session: AsyncSession, user_id: str, ticker: str
    ) -> ActiveThesisRef | None:
        thesis = await ThesisRepository(session).get_active_by_user_and_ticker(user_id, ticker)
        if thesis is None:
            return None
        return ActiveThesisRef(id=thesis.id, stop_loss=thesis.stop_loss)

    async def record_actual_entry_price(
        self,
        session: AsyncSession,
        *,
        thesis_id: int,
        user_id: str,
        actual_price: float,
    ) -> None:
        result = await session.execute(
            select(Thesis).where(
                Thesis.id == thesis_id,
                Thesis.user_id == user_id,
            )
        )
        thesis = result.scalar_one_or_none()
        if thesis is not None and thesis.actual_entry_price is None:
            thesis.actual_entry_price = actual_price
            logger.info(
                "thesis.actual_entry_price_set",
                thesis_id=thesis_id,
                ticker=thesis.ticker,
                actual_entry_price=actual_price,
                entry_price=thesis.entry_price,
            )

    async def log_decision(
        self,
        session: AsyncSession,
        *,
        quote_service: Any,
        user_id: str,
        thesis_id: int | None,
        ticker: str,
        decision_type: str,
        rationale: str,
        execution_price: float | None,
        advice_id: int | None,
    ) -> None:
        svc = DecisionService(session=session, quote_service=quote_service)
        await svc.log_decision(
            user_id=user_id,
            thesis_id=thesis_id,
            ticker=ticker,
            decision_type=decision_type,
            rationale=rationale,
            execution_price=execution_price,
            advice_id=advice_id,
        )
