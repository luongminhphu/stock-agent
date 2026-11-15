"""ShellQuery — data for the /app shell: market strip and ticker search.

Owner: readmodel (read-only projection over market quotes + the symbol registry +
the user's known tickers). No AI, no writes, no market adapters: the quote service
and the registry are passed in.

* ``market_strip``: a handful of index quotes with the time the numbers refer to.
  Percent changes are returned as ratios (0.0048 = +0.48%), per the v2 convention.
* ``search_symbols``: ranks registry entries for a query typed in the search box.
  Tickers the user already holds/watches/plans come first; Vietnamese names match
  without diacritics ("vinamilk", "sua" → "Sữa").
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from src.platform.logging import get_logger

logger = get_logger(__name__)

# Shown left to right in the strip. Missing quotes are skipped, not faked.
STRIP_SYMBOLS: tuple[tuple[str, str], ...] = (
    ("VNINDEX", "VN-Index"),
    ("VN30", "VN30"),
    ("HNXINDEX", "HNX"),
    ("VN30F1M", "VN30F1M"),
)

SEARCH_LIMIT_MAX = 20


@dataclass(frozen=True)
class StripItem:
    symbol: str
    label: str
    price: float
    change: float
    change_ratio: float  # 0.0048 = +0.48%
    at: datetime


@dataclass(frozen=True)
class SymbolHit:
    ticker: str
    name: str
    exchange: str
    known: bool  # in the user's portfolio, watchlist or plans


class _QuoteLike(Protocol):
    ticker: str
    price: float
    change: float
    change_pct: float
    timestamp: datetime


class _SymbolLike(Protocol):
    ticker: str
    name: str
    exchange: Any


def strip_items(quotes: Iterable[_QuoteLike]) -> list[StripItem]:
    """Pure: order quotes like STRIP_SYMBOLS, drop unknown/empty ones."""
    by_symbol = {q.ticker.upper(): q for q in quotes}
    items: list[StripItem] = []
    for symbol, label in STRIP_SYMBOLS:
        q = by_symbol.get(symbol)
        if q is None or not q.price:
            continue
        items.append(
            StripItem(
                symbol=symbol,
                label=label,
                price=float(q.price),
                change=float(q.change),
                change_ratio=round(float(q.change_pct) / 100, 6),
                at=q.timestamp,
            )
        )
    return items


async def market_strip(quote_service: Any) -> list[StripItem]:
    """Index quotes for the strip. Raises on provider failure (caller marks partial)."""
    quotes = await quote_service.get_bulk_quotes([s for s, _ in STRIP_SYMBOLS])
    return strip_items(quotes)


def fold(text: str) -> str:
    """Lower-case, strip Vietnamese diacritics (đ → d) for accent-insensitive matching."""
    decomposed = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def search_symbols(
    query: str,
    symbols: Iterable[_SymbolLike],
    known: set[str],
    limit: int = 8,
) -> list[SymbolHit]:
    """Pure ranking. Order: exact ticker, ticker prefix, name word prefix, name contains.

    Within a rank, the user's known tickers come first, then alphabetical.
    """
    q = query.strip()
    if not q:
        return []
    limit = max(1, min(limit, SEARCH_LIMIT_MAX))
    q_ticker = q.upper()
    q_name = fold(q)
    scored: list[tuple[int, int, str, _SymbolLike]] = []
    for s in symbols:
        ticker = s.ticker.upper()
        name = fold(s.name or "")
        if ticker == q_ticker:
            rank = 0
        elif ticker.startswith(q_ticker):
            rank = 1
        elif len(q_name) >= 2 and any(w.startswith(q_name) for w in name.split()):
            rank = 2
        elif len(q_name) >= 3 and q_name in name:
            rank = 3
        else:
            continue
        scored.append((rank, 0 if ticker in known else 1, ticker, s))
    scored.sort(key=lambda x: x[:3])
    return [
        SymbolHit(
            ticker=t,
            name=s.name or "",
            exchange=str(getattr(s.exchange, "value", s.exchange) or ""),
            known=k == 0,
        )
        for _, k, t, s in scored[:limit]
    ]


async def search_for_user(
    session: Any, registry: Any, query: str, limit: int = 8
) -> list[SymbolHit]:
    """Search the registry, ranking the user's known tickers first."""
    from src.readmodel.universe_query import known_tickers  # noqa: PLC0415

    try:
        known = await known_tickers(session)
    except Exception as exc:  # noqa: BLE001 — ranking hint only; search still works
        logger.warning("readmodel.shell_query.known_tickers_failed", error_type=type(exc).__name__)
        known = set()
    return search_symbols(query, registry.list_all(), known, limit)
