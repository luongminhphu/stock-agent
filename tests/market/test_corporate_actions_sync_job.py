"""market.corporate_actions_sync: idempotent VCI sync under @guarded (fake VCI transport)."""

from __future__ import annotations

import datetime as dt
import json

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

import src.platform.scheduling as scheduling
from src.market.corporate_actions import MANUAL_SOURCE, CorporateActionRepository
from src.market.jobs import (
    CORPORATE_ACTIONS_TAIL_DAYS,
    JOB_CORPORATE_ACTIONS_SYNC,
    CorporateActionSyncJob,
    sync_corporate_actions,
)
from src.market.models import CorporateActionRecord
from src.stats.adjust import CorporateAction, CorporateActionKind

ICT = dt.timezone(dt.timedelta(hours=7))
TODAY = dt.date(2026, 11, 16)  # a Monday trading day

EVENTS = {
    "FPT": [
        {
            "eventCode": "DIV",
            "eventTitleEn": "Cash Dividend - Interim 2 2023 - 1,000 VND",
            "exrightDate": "2024-06-12T00:00:00",
            "valuePerShare": 1000.0,
        },
        {
            "eventCode": "ISS",
            "eventTitleEn": "Share Issue - Stock dividend ratio 20.0%",
            "exrightDate": "2022-06-13T00:00:00",
            "exerciseRatio": 0.2,
        },
    ],
    "SSI": [
        {
            "eventCode": "DIV",
            "eventTitleEn": "Cash Dividend - 2025 - 1,000 VND",
            "exrightDate": "2026-07-01T00:00:00",
            "valuePerShare": 1000.0,
        }
    ],
}


@pytest.fixture(autouse=True)
def _restore_calendar(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scheduling, "_trading_day_fn", scheduling._trading_day_fn)


class FakeVci:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.fail = fail or set()
        self.seen: list[dict[str, str]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        self.seen.append(params)
        assert request.url.host == "iq.vietcap.com.vn"
        if params["ticker"] in self.fail:
            return httpx.Response(503)
        lo, hi = params["fromDate"], params["toDate"]
        content = [
            e
            for e in EVENTS.get(params["ticker"], [])
            if lo <= e["exrightDate"][:10].replace("-", "") <= hi
        ]
        return httpx.Response(200, text=json.dumps({"data": {"content": content, "last": True}}))

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


async def _rows(sf) -> list[CorporateActionRecord]:
    async with sf() as s:
        return list((await s.execute(select(CorporateActionRecord))).scalars().all())


async def test_sync_is_idempotent_full_history_first_then_tail(engine):
    sf = async_sessionmaker(engine, expire_on_commit=False)
    vci = FakeVci()
    async with vci.client() as client:
        first = await sync_corporate_actions(
            ["fpt", "SSI", "VNINDEX", ""], session_factory=sf, client=client, today=TODAY
        )
        assert (first.tickers, first.inserted, first.failed) == (2, 3, ())
        assert {p["ticker"] for p in vci.seen} == {"FPT", "SSI"}  # indices skipped
        assert {p["fromDate"] for p in vci.seen} == {"20000101"}
        vci.seen.clear()
        again = await sync_corporate_actions(
            ["FPT", "SSI"], session_factory=sf, client=client, today=TODAY
        )
    assert again.inserted == 0
    tail = (TODAY - dt.timedelta(days=CORPORATE_ACTIONS_TAIL_DAYS)).strftime("%Y%m%d")
    assert {p["fromDate"] for p in vci.seen} == {tail}
    assert {p["toDate"] for p in vci.seen} == {TODAY.strftime("%Y%m%d")}
    assert len(await _rows(sf)) == 3


async def test_manual_rows_are_never_overwritten(engine):
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        await CorporateActionRepository(s).add_if_absent(
            "FPT",
            [
                CorporateAction(
                    ex_date=dt.date(2024, 6, 12),
                    kind=CorporateActionKind.CASH_DIVIDEND,
                    cash_per_share=1500.0,
                )
            ],
            source=MANUAL_SOURCE,
        )
        await s.commit()
    vci = FakeVci()
    async with vci.client() as client:
        res = await sync_corporate_actions(["FPT"], session_factory=sf, client=client, today=TODAY)
    assert res.inserted == 0  # FPT already has a row -> tail window, same key kept
    rows = await _rows(sf)
    assert [(r.source, r.cash_per_share) for r in rows] == [(MANUAL_SOURCE, 1500.0)]


async def test_one_failing_ticker_does_not_stop_the_others(engine):
    sf = async_sessionmaker(engine, expire_on_commit=False)
    vci = FakeVci(fail={"FPT"})
    async with vci.client() as client:
        res = await sync_corporate_actions(
            ["FPT", "SSI"], session_factory=sf, client=client, today=TODAY
        )
    assert res.failed == ("FPT",) and res.inserted == 1
    assert {r.ticker for r in await _rows(sf)} == {"SSI"}


async def test_guarded_job_runs_once_per_trading_day_and_retries_failures(
    engine, monkeypatch: pytest.MonkeyPatch
):
    sf = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(
        scheduling, "now_ict", lambda: dt.datetime.combine(TODAY, dt.time(17, 30), ICT)
    )
    vci = FakeVci(fail={"FPT"})

    async def tickers() -> set[str]:
        return {"FPT", "SSI"}

    job = CorporateActionSyncJob(tickers, sf, client_factory=vci.client)
    assert job.run.job_spec is JOB_CORPORATE_ACTIONS_SYNC  # type: ignore[attr-defined]
    assert await job.run() == "failed"  # FPT down: the day is not marked done
    assert job.last_result is not None and job.last_result.failed == ("FPT",)
    vci.fail.clear()
    assert await job.run() == "ok"
    assert await job.run() == "already_done"
    assert len(await _rows(sf)) == 3


async def test_guarded_job_skips_non_trading_days(engine, monkeypatch: pytest.MonkeyPatch):
    sunday = dt.date(2026, 11, 15)
    monkeypatch.setattr(
        scheduling, "now_ict", lambda: dt.datetime.combine(sunday, dt.time(17, 30), ICT)
    )
    vci = FakeVci()

    async def tickers() -> set[str]:
        return {"FPT"}

    job = CorporateActionSyncJob(tickers, async_sessionmaker(engine), client_factory=vci.client)
    assert await job.run() == "not_scheduled"
    assert vci.seen == []


def test_job_spec_documents_the_intended_slot():
    spec = JOB_CORPORATE_ACTIONS_SYNC
    assert spec.name == "market.corporate_actions_sync" and spec.calendar == "trading_day"
    assert spec.once_per_day and spec.slot_ict == dt.time(17, 30)
    assert spec.catchup_until_ict == dt.time(21, 0)
