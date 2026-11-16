"""ThesisSnapshotService — daily price snapshot writes for active theses.

Owner: thesis segment.

Called by thesis.snapshot_job.run_snapshot_job after it fetches live prices.
This service owns the full write concern:
  - Load active theses with entry_price set
  - Compute pnl_pct from price_map
  - Upsert one ThesisSnapshot per (thesis, ICT day) (S-14)
  - Commit the session

Design rules:
- Accepts a pre-built price_map {ticker: price} so it does NOT import
  QuoteService or any market adapter. Market segment provides the prices.
- Session is created internally so the scheduler stays stateless.
- Skips theses whose ticker is not in price_map (logs warning).
- Returns the count of snapshots written for logging/monitoring.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.platform.logging import get_logger
from src.platform.scheduling import now_ict
from src.thesis.models import Thesis, ThesisSnapshot, ThesisStatus

logger = get_logger(__name__)


class ThesisSnapshotService:
    """Writes daily ThesisSnapshot records for all active theses.

    Inject a session per call (caller owns session lifecycle), or use
    the class method `run_with_new_session` for scheduler use-cases.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_active_tickers(self) -> list[str]:
        """Return unique tickers for all active theses that have an entry_price set.

        Called by thesis.snapshot_job.run_snapshot_job so the market segment never needs
        to import Thesis / ThesisStatus models directly.

        Returns:
            Deduplicated list of uppercase ticker strings.
        """
        result = await self._session.execute(
            select(Thesis.ticker).where(
                Thesis.status == ThesisStatus.ACTIVE,
                Thesis.entry_price.is_not(None),
            )
        )
        return list({row[0] for row in result.all()})

    async def record_daily_snapshots(self, price_map: dict[str, float]) -> int:
        """Create ThesisSnapshot rows for active theses present in price_map.

        Args:
            price_map: {TICKER: price_in_VND} — provided by market segment.

        Returns:
            Number of snapshot rows written.
        """
        if not price_map:
            logger.info("thesis.snapshot_service.empty_price_map")
            return 0

        result = await self._session.execute(
            select(Thesis).where(
                Thesis.status == ThesisStatus.ACTIVE,
                Thesis.entry_price.is_not(None),
            )
        )
        theses = result.scalars().all()

        if not theses:
            logger.info("thesis.snapshot_service.no_active_theses")
            return 0

        now = datetime.now(UTC)
        day = now_ict().date()
        values: list[dict[str, object]] = []

        for thesis in theses:
            price = price_map.get(thesis.ticker)
            if price is None:
                logger.warning(
                    "thesis.snapshot_service.missing_price",
                    ticker=thesis.ticker,
                    thesis_id=thesis.id,
                )
                continue

            pnl_pct: float | None = None
            if thesis.entry_price and thesis.entry_price > 0:
                pnl_pct = (price - thesis.entry_price) / thesis.entry_price * 100

            values.append(
                {
                    "thesis_id": thesis.id,
                    "snapshot_date": day,
                    "price_at_snapshot": price,
                    "pnl_pct": pnl_pct,
                    "score_at_snapshot": thesis.score,
                    "snapshotted_at": now,
                }
            )

        written = len(values)
        if written:
            # S-14: upsert on (thesis_id, snapshot_date): a second run on the same ICT
            # day (manual /run_snapshot, restart) refreshes the row, never duplicates.
            await self._session.execute(_upsert_stmt(self._session, values))
            await self._session.commit()
            logger.info(
                "thesis.snapshot_service.committed",
                snapshots_written=written,
                total_active=len(theses),
                snapshot_date=day.isoformat(),
            )

        return written


def _upsert_stmt(session: AsyncSession, values: list[dict[str, object]]) -> Any:
    """INSERT ... ON CONFLICT (thesis_id, snapshot_date) DO UPDATE (PostgreSQL / SQLite)."""
    from sqlalchemy.dialects import postgresql, sqlite

    if session.get_bind().dialect.name == "postgresql":
        stmt: Any = postgresql.insert(ThesisSnapshot).values(values)
    else:
        stmt = sqlite.insert(ThesisSnapshot).values(values)
    return stmt.on_conflict_do_update(
        index_elements=["thesis_id", "snapshot_date"],
        set_={
            "price_at_snapshot": stmt.excluded.price_at_snapshot,
            "pnl_pct": stmt.excluded.pnl_pct,
            "score_at_snapshot": stmt.excluded.score_at_snapshot,
            "snapshotted_at": stmt.excluded.snapshotted_at,
        },
    )
