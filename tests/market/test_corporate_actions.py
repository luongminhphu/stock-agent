"""market_corporate_actions: model/enum agreement, insert-if-absent, merge, VCI parsing/sync."""

from __future__ import annotations

import json
from datetime import date

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.market.adapters.vci_corporate_actions import parse_event, parse_events
from src.market.corporate_actions import (
    MANUAL_SOURCE,
    CorporateActionRepository,
    merge_same_key,
    sync_from_vci,
)
from src.market.models import CORPORATE_ACTION_KINDS, CorporateActionRecord
from src.stats.adjust import CorporateAction, CorporateActionKind

K = CorporateActionKind
EX = date(2024, 6, 12)


def test_model_kinds_match_stats_enum_and_migration():
    from importlib import import_module

    migration = import_module("migrations.versions.0015_market_corporate_actions")
    assert tuple(k.value for k in K) == CORPORATE_ACTION_KINDS
    assert migration._KINDS == CORPORATE_ACTION_KINDS


async def test_add_if_absent_then_list(session):
    repo = CorporateActionRepository(session)
    actions = [
        CorporateAction(ex_date=EX, kind=K.CASH_DIVIDEND, cash_per_share=1000),
        CorporateAction(ex_date=EX, kind=K.BONUS_SHARES, ratio=0.15),
        CorporateAction(ex_date=date(2022, 6, 13), kind=K.STOCK_DIVIDEND, ratio=0.2),
    ]
    assert await repo.add_if_absent("fpt", actions, source=MANUAL_SOURCE) == 3
    await session.commit()
    listed = await repo.list_for("FPT")
    assert [a.ex_date for a in listed] == [date(2022, 6, 13), EX, EX]
    assert set(listed) == set(actions)
    assert await repo.list_for("FPT", start=date(2023, 1, 1)) == [
        a for a in listed if a.ex_date == EX
    ]
    assert await repo.list_for("VNM") == []


async def test_existing_row_is_never_overwritten(session):
    repo = CorporateActionRepository(session)
    manual = CorporateAction(ex_date=EX, kind=K.RIGHTS_ISSUE, ratio=0.2, subscription_price=10000)
    await repo.add_if_absent("SSI", [manual], source=MANUAL_SOURCE)
    vci = CorporateAction(ex_date=EX, kind=K.RIGHTS_ISSUE, ratio=0.2)
    assert await repo.add_if_absent("SSI", [vci], source="vci") == 0
    rows = (await session.execute(select(CorporateActionRecord))).scalars().all()
    assert len(rows) == 1
    assert rows[0].source == MANUAL_SOURCE and rows[0].subscription_price == 10000


async def test_unique_and_check_constraints_enforced(session):
    session.add(CorporateActionRecord(ticker="AAA", ex_date=EX, kind="merger", source="manual"))
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()
    for _ in range(2):
        session.add(
            CorporateActionRecord(ticker="AAA", ex_date=EX, kind="split", ratio=2, source="manual")
        )
    with pytest.raises(IntegrityError):
        await session.flush()


def test_merge_same_key_adds_cash_and_ratios():
    merged = merge_same_key(
        [
            CorporateAction(ex_date=EX, kind=K.CASH_DIVIDEND, cash_per_share=1000),
            CorporateAction(ex_date=EX, kind=K.CASH_DIVIDEND, cash_per_share=500),
            CorporateAction(ex_date=EX, kind=K.BONUS_SHARES, ratio=0.1),
            CorporateAction(ex_date=EX, kind=K.BONUS_SHARES, ratio=0.05),
        ]
    )
    by_kind = {a.kind: a for a in merged}
    assert by_kind[K.CASH_DIVIDEND].cash_per_share == 1500
    assert by_kind[K.BONUS_SHARES].ratio == pytest.approx(0.15)


# Trimmed copies of real VCI events (FPT, SSI, 18/11/2026).
VCI_EVENTS = [
    {
        "eventCode": "DIV",
        "eventTitleEn": "Cash Dividend - Interim 2 2023 - 1,000 VND",
        "exrightDate": "2024-06-12T00:00:00",
        "valuePerShare": 1000.0,
        "exerciseRatio": 0.1,
    },
    {
        "eventCode": "ISS",
        "eventTitleEn": "Share Issue - Bonus Issue ratio 15.0%",
        "exrightDate": "2024-06-12T00:00:00",
        "exerciseRatio": 0.15,
    },
    {
        "eventCode": "ISS",
        "eventTitleEn": "Share Issue - Stock dividend ratio 20.0%",
        "exrightDate": "2022-06-13T00:00:00",
        "exerciseRatio": 0.2,
    },
    {
        "eventCode": "ISS",
        "eventTitleEn": "Share Issue - Rights issue ratio 20.0%",
        "exrightDate": "2025-12-08T00:00:00",
        "exerciseRatio": 0.2,
    },
    {
        "eventCode": "ISS",
        "eventTitleEn": "Share Issue - ESOP ratio 0.5%",
        "exrightDate": "2026-06-24T00:00:00",
        "exerciseRatio": 0.00499,
    },
    {
        "eventCode": "ISS",
        "eventTitleEn": "Share Issue - Private Placements ratio 5.3%",
        "exrightDate": "2025-08-29T00:00:00",
        "exerciseRatio": 0.0527,
    },
    # Announced, ex-date not fixed yet.
    {
        "eventCode": "DIV",
        "eventTitleEn": "Cash Dividend - Interim 1 2026 - 1,000 VND",
        "displayDate1": "2026-11-17T00:00:00",
        "valuePerShare": 1000.0,
    },
    {"eventCode": "ISS", "eventTitleEn": "Share Issue - ESOP", "exrightDate": "bad"},
]


def test_parse_vci_events_maps_kinds_and_skips_non_adjusting():
    actions = parse_events(VCI_EVENTS)
    assert actions == [
        CorporateAction(ex_date=EX, kind=K.CASH_DIVIDEND, cash_per_share=1000),
        CorporateAction(ex_date=EX, kind=K.BONUS_SHARES, ratio=0.15),
        CorporateAction(ex_date=date(2022, 6, 13), kind=K.STOCK_DIVIDEND, ratio=0.2),
        CorporateAction(ex_date=date(2025, 12, 8), kind=K.RIGHTS_ISSUE, ratio=0.2),
    ]
    assert actions[3].subscription_price is None  # VCI gives no subscription price
    assert (
        parse_event({"eventCode": "DIV", "exrightDate": "2024-01-02", "valuePerShare": 0}) is None
    )


async def test_sync_from_vci_paginates_and_inserts_missing(session):
    pages = {
        "0": {"data": {"content": VCI_EVENTS[:3], "last": False}},
        "1": {"data": {"content": VCI_EVENTS[3:], "last": True}},
    }
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        seen.append(params)
        assert request.url.host == "iq.vietcap.com.vn"
        return httpx.Response(200, text=json.dumps(pages[params["page"]]))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        inserted = await sync_from_vci(
            session, "FPT", client=client, from_date=date(2018, 1, 1), to_date=date(2026, 11, 18)
        )
        assert inserted == 4
        again = await sync_from_vci(
            session, "FPT", client=client, from_date=date(2018, 1, 1), to_date=date(2026, 11, 18)
        )
        assert again == 0
    assert [p["page"] for p in seen] == ["0", "1", "0", "1"]
    assert seen[0]["ticker"] == "FPT" and seen[0]["eventCode"] == "DIV,ISS"
    rows = (await session.execute(select(CorporateActionRecord))).scalars().all()
    assert {r.source for r in rows} == {"vci"}


async def test_sync_from_vci_propagates_http_errors(session):
    transport = httpx.MockTransport(lambda request: httpx.Response(503))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await sync_from_vci(
                session,
                "FPT",
                client=client,
                from_date=date(2024, 1, 1),
                to_date=date(2024, 12, 31),
            )
