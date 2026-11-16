"""S-14 — one daily price snapshot per thesis per ICT day; review snapshots unaffected."""

from __future__ import annotations

import datetime as dt

import pytest
from sqlalchemy import select

import src.thesis.snapshot_service as snapshot_service
from src.platform.db import AsyncSessionLocal
from src.thesis.models import Thesis, ThesisSnapshot, ThesisStatus
from src.thesis.snapshot_service import ThesisSnapshotService

ICT = dt.timezone(dt.timedelta(hours=7))


async def _seed() -> int:
    async with AsyncSessionLocal() as s:
        t = Thesis(
            user_id="u-snap",
            ticker="HPG",
            title="t",
            status=ThesisStatus.ACTIVE,
            entry_price=20000.0,
        )
        s.add(t)
        await s.commit()
        return t.id


async def _record(price: float) -> int:
    async with AsyncSessionLocal() as s:
        return await ThesisSnapshotService(s).record_daily_snapshots({"HPG": price})


async def _rows(thesis_id: int) -> list[ThesisSnapshot]:
    async with AsyncSessionLocal() as s:
        q = select(ThesisSnapshot).where(ThesisSnapshot.thesis_id == thesis_id)
        return list((await s.execute(q.order_by(ThesisSnapshot.id))).scalars().all())


@pytest.mark.anyio
async def test_same_day_rerun_upserts_instead_of_duplicating(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tid = await _seed()
    monkeypatch.setattr(
        snapshot_service, "now_ict", lambda: dt.datetime(2026, 11, 16, 15, 10, tzinfo=ICT)
    )

    assert await _record(22000.0) == 1
    assert await _record(23000.0) == 1

    rows = await _rows(tid)
    assert len(rows) == 1
    assert rows[0].snapshot_date == dt.date(2026, 11, 16)
    assert rows[0].price_at_snapshot == 23000.0
    assert rows[0].pnl_pct == pytest.approx(15.0)


@pytest.mark.anyio
async def test_next_day_adds_a_row_and_review_snapshots_do_not_conflict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tid = await _seed()
    days = iter(
        [
            dt.datetime(2026, 11, 16, 15, 10, tzinfo=ICT),
            dt.datetime(2026, 11, 17, 15, 10, tzinfo=ICT),
        ]
    )
    monkeypatch.setattr(snapshot_service, "now_ict", lambda: next(days))
    async with AsyncSessionLocal() as s:  # two review snapshots, same day, NULL snapshot_date
        s.add_all([ThesisSnapshot(thesis_id=tid, score=60.0, verdict="BULLISH") for _ in range(2)])
        await s.commit()

    await _record(22000.0)
    await _record(21000.0)

    price_rows = [r for r in await _rows(tid) if r.snapshot_date is not None]
    assert [r.snapshot_date for r in price_rows] == [dt.date(2026, 11, 16), dt.date(2026, 11, 17)]
    assert len(await _rows(tid)) == 4
