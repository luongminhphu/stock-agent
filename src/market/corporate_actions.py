"""Corporate-action table (``market_corporate_actions``): read, insert-if-absent, VCI sync.

Rows are keyed by (ticker, ex_date, kind) and never overwritten: a row entered by hand
(``source="manual"``) wins over a later source sync. Two events of the same kind on the same
ex-date (e.g. interim and final cash dividends) are merged before insert so the key holds.
Callers own the transaction: nothing here commits.

Owner: market segment.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.market.adapters.vci_corporate_actions import SOURCE as VCI_SOURCE
from src.market.adapters.vci_corporate_actions import fetch_corporate_actions
from src.market.models import CorporateActionRecord
from src.platform.logging import get_logger
from src.stats.adjust import CorporateAction, CorporateActionKind

logger = get_logger(__name__)

MANUAL_SOURCE = "manual"
_KEY = ["ticker", "ex_date", "kind"]


def merge_same_key(actions: Iterable[CorporateAction]) -> list[CorporateAction]:
    """Combine actions sharing (ex_date, kind): cash and ratios add up.

    For rights issues the subscription price of the first one is kept (two rights issues of
    one ticker on one ex-date do not occur in practice).
    """
    merged: dict[tuple[date, CorporateActionKind], CorporateAction] = {}
    for a in actions:
        key = (a.ex_date, a.kind)
        prev = merged.get(key)
        if prev is None:
            merged[key] = a
        elif a.kind is CorporateActionKind.SPLIT:
            merged[key] = prev.model_copy(update={"ratio": (prev.ratio or 1.0) * (a.ratio or 1.0)})
        else:
            merged[key] = prev.model_copy(
                update={
                    "ratio": _add(prev.ratio, a.ratio),
                    "cash_per_share": _add(prev.cash_per_share, a.cash_per_share),
                }
            )
    return sorted(merged.values(), key=lambda x: (x.ex_date, x.kind.value))


def _add(a: float | None, b: float | None) -> float | None:
    return None if a is None and b is None else (a or 0.0) + (b or 0.0)


def _to_action(row: CorporateActionRecord) -> CorporateAction:
    return CorporateAction(
        ex_date=row.ex_date,
        kind=CorporateActionKind(row.kind),
        ratio=row.ratio,
        cash_per_share=row.cash_per_share,
        subscription_price=row.subscription_price,
    )


class CorporateActionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for(
        self, ticker: str, *, start: date | None = None, end: date | None = None
    ) -> list[CorporateAction]:
        stmt = select(CorporateActionRecord).where(CorporateActionRecord.ticker == ticker.upper())
        if start is not None:
            stmt = stmt.where(CorporateActionRecord.ex_date >= start)
        if end is not None:
            stmt = stmt.where(CorporateActionRecord.ex_date <= end)
        stmt = stmt.order_by(CorporateActionRecord.ex_date, CorporateActionRecord.kind)
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_action(r) for r in rows]

    async def add_if_absent(
        self, ticker: str, actions: Iterable[CorporateAction], *, source: str
    ) -> int:
        """Insert actions whose key is not stored yet; return how many rows were inserted."""
        rows = [
            {
                "ticker": ticker.upper(),
                "ex_date": a.ex_date,
                "kind": a.kind.value,
                "ratio": a.ratio,
                "cash_per_share": a.cash_per_share,
                "subscription_price": a.subscription_price,
                "source": source,
            }
            for a in merge_same_key(actions)
        ]
        if not rows:
            return 0
        dialect = self._session.get_bind().dialect.name
        insert = sqlite_insert if dialect == "sqlite" else pg_insert
        stmt = insert(CorporateActionRecord).values(rows)
        stmt = stmt.on_conflict_do_nothing(index_elements=_KEY)
        result = await self._session.execute(stmt)
        return int(getattr(result, "rowcount", 0) or 0)


async def sync_from_vci(
    session: AsyncSession,
    ticker: str,
    *,
    client: httpx.AsyncClient,
    from_date: date,
    to_date: date,
) -> int:
    """Fetch the ticker's events from VCI and insert the missing ones (caller commits).

    Network or parse errors propagate so a job wrapper can record the failure.
    """
    actions = await fetch_corporate_actions(client, ticker, from_date, to_date)
    inserted = await CorporateActionRepository(session).add_if_absent(
        ticker, actions, source=VCI_SOURCE
    )
    logger.info(
        "market.corporate_actions.synced", ticker=ticker, fetched=len(actions), inserted=inserted
    )
    return inserted
