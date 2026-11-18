"""VCI (Vietcap IQ) corporate events -> ``src.stats.adjust.CorporateAction``.

Endpoint (verified 18/11/2026, no auth):
    GET https://iq.vietcap.com.vn/api/iq-insight-service/v1/events
        ?ticker=FPT&fromDate=YYYYMMDD&toDate=YYYYMMDD&eventCode=DIV,ISS&page=0&size=100
Response: ``{"data": {"content": [...], "last": bool, ...}}``; each event has ``eventCode``
(DIV = cash dividend, ISS = share issue), ``eventTitleEn``, ``exrightDate`` (ex-date, missing
while not yet fixed), ``valuePerShare`` (VND, cash dividends) and ``exerciseRatio``.

Mapping (by ``eventTitleEn`` for ISS): "Stock dividend" -> stock_dividend, "Bonus Issue" ->
bonus_shares, "Rights issue" -> rights_issue (VCI gives no subscription price, so the price is
left empty and stats skips it with a data warning until entered by hand). ESOP and private
placements do not change the exchange reference price and are ignored, as are events without
an ex-date or with a zero ratio/amount.

Owner: market segment.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from typing import Any

import httpx

from src.market.adapters.http_guard import guarded_request
from src.stats.adjust import CorporateAction, CorporateActionKind

URL = "https://iq.vietcap.com.vn/api/iq-insight-service/v1/events"
SOURCE = "vci"
_PAGE_SIZE = 100
_MAX_PAGES = 10
_HEADERS = {
    "Accept": "application/json",
    "Origin": "https://trading.vietcap.com.vn",
    "Referer": "https://trading.vietcap.com.vn/",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
}
_ISS_KINDS: tuple[tuple[str, CorporateActionKind], ...] = (
    ("stock dividend", CorporateActionKind.STOCK_DIVIDEND),
    ("bonus issue", CorporateActionKind.BONUS_SHARES),
    ("rights issue", CorporateActionKind.RIGHTS_ISSUE),
)


def _ex_date(raw: Any) -> date | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return datetime.fromisoformat(raw).date()
    except ValueError:
        return None


def _positive(raw: Any) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def parse_event(event: dict[str, Any]) -> CorporateAction | None:
    """One VCI event -> CorporateAction, or None when it does not adjust prices."""
    ex = _ex_date(event.get("exrightDate"))
    if ex is None:
        return None
    code = str(event.get("eventCode") or "").upper()
    if code == "DIV":
        cash = _positive(event.get("valuePerShare"))
        if cash is None:
            return None
        return CorporateAction(
            ex_date=ex, kind=CorporateActionKind.CASH_DIVIDEND, cash_per_share=cash
        )
    if code != "ISS":
        return None
    title = str(event.get("eventTitleEn") or "").lower()
    ratio = _positive(event.get("exerciseRatio"))
    for needle, kind in _ISS_KINDS:
        if needle in title and ratio is not None:
            return CorporateAction(ex_date=ex, kind=kind, ratio=ratio)
    return None


def parse_events(events: Iterable[Any]) -> list[CorporateAction]:
    out = [parse_event(e) for e in events if isinstance(e, dict)]
    return [a for a in out if a is not None]


async def fetch_corporate_actions(
    client: httpx.AsyncClient, ticker: str, from_date: date, to_date: date
) -> list[CorporateAction]:
    """All price-adjusting events of ``ticker`` with an ex-date in the range (raises on error)."""
    actions: list[CorporateAction] = []
    for page in range(_MAX_PAGES):
        params: dict[str, str | int] = {
            "ticker": ticker.upper(),
            "fromDate": from_date.strftime("%Y%m%d"),
            "toDate": to_date.strftime("%Y%m%d"),
            "eventCode": "DIV,ISS",
            "page": page,
            "size": _PAGE_SIZE,
        }
        resp = await guarded_request(client, "GET", URL, params=params, headers=_HEADERS)
        resp.raise_for_status()
        body = resp.json()
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict):
            break
        content = data.get("content")
        actions.extend(parse_events(content if isinstance(content, list) else []))
        if data.get("last", True):
            break
    return [a for a in actions if from_date <= a.ex_date <= to_date]
