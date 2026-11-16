"""Small read-only lookups for adapters (api, bot).

Owner: readmodel. Adapters must not import ``*.repository`` (contract
adapters-no-repository, plan §3.1); simple reads they need go through here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def open_positions(session: AsyncSession, user_id: str) -> list[Any]:
    """Open stock positions of the user (ORM rows, read-only use)."""
    from src.portfolio.repository import PortfolioRepository  # noqa: PLC0415

    return list(await PortfolioRepository(session).list_open_positions(user_id))


async def thesis_tickers(
    session: AsyncSession, user_id: str, statuses: tuple[Any, ...]
) -> list[str]:
    """Distinct thesis tickers with one of ``statuses``, newest first."""
    from src.thesis.repository import ThesisRepository  # noqa: PLC0415

    return await ThesisRepository(session).list_active_tickers(user_id, statuses=statuses)
