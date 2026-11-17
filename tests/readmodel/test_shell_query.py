"""readmodel.shell_query — market strip shaping and ticker search ranking (pure)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import pytest

from src.readmodel.shell_query import fold, market_strip, search_symbols, strip_items

T0 = datetime(2026, 11, 14, 7, 5, tzinfo=UTC)


@dataclass
class Q:
    ticker: str
    price: float
    change: float
    change_pct: float
    timestamp: datetime = T0


@dataclass
class S:
    ticker: str
    name: str
    exchange: str = "HOSE"


def test_strip_orders_by_fixed_list_and_converts_percent_to_ratio() -> None:
    items = strip_items([Q("VN30", 1352.1, -2.4, -0.18), Q("vnindex", 1284.56, 6.1, 0.48)])
    assert [i.symbol for i in items] == ["VNINDEX", "VN30"]
    assert items[0].label == "VN-Index"
    assert items[0].change_ratio == pytest.approx(0.0048)
    assert items[1].change_ratio == pytest.approx(-0.0018)


def test_strip_skips_unknown_and_empty_quotes() -> None:
    items = strip_items([Q("FPT", 124600, 1100, 0.89), Q("HNX30", 0, 0, 0)])
    assert items == []


async def test_market_strip_asks_for_every_strip_symbol() -> None:
    asked: list[list[str]] = []

    class Svc:
        async def get_bulk_quotes(self, tickers: list[str]) -> list[Q]:
            asked.append(tickers)
            return [Q("VNINDEX", 1284.56, 6.1, 0.48)]

    items = await market_strip(Svc())
    assert asked == [["VNINDEX", "VN30", "HNX30", "VN30F1M"]]
    assert len(items) == 1


def test_fold_strips_vietnamese_diacritics() -> None:
    assert fold("Sữa Việt Nam") == "sua viet nam"
    assert fold("Đất Xanh") == "dat xanh"


SYMBOLS = [
    S("FPT", "Công ty Cổ phần FPT"),
    S("FPTS", "Chứng khoán FPT"),
    S("VNM", "Sữa Việt Nam"),
    S("HPG", "Tập đoàn Hòa Phát"),
    S("FRT", "Bán lẻ Kỹ thuật số FPT"),
]


def test_search_exact_ticker_first_then_prefix() -> None:
    hits = search_symbols("fpt", SYMBOLS, known=set())
    assert [h.ticker for h in hits][:2] == ["FPT", "FPTS"]
    # name contains "fpt" → after ticker matches
    assert "FRT" in [h.ticker for h in hits]


def test_search_known_tickers_rank_first_within_a_rank() -> None:
    hits = search_symbols("f", SYMBOLS, known={"FRT"})
    assert hits[0].ticker == "FRT" and hits[0].known is True
    assert all(h.known is False for h in hits[1:])


def test_search_name_without_diacritics() -> None:
    assert [h.ticker for h in search_symbols("sua", SYMBOLS, known=set())] == ["VNM"]
    assert [h.ticker for h in search_symbols("hoa phat", SYMBOLS, known=set())] == ["HPG"]


def test_search_limit_and_blank_query() -> None:
    assert search_symbols("   ", SYMBOLS, known=set()) == []
    assert len(search_symbols("f", SYMBOLS, known=set(), limit=1)) == 1
    assert len(search_symbols("f", SYMBOLS, known=set(), limit=500)) <= 20


def test_search_single_letter_does_not_match_inside_names() -> None:
    # "a" is a prefix of no ticker here and too short for a name match.
    assert search_symbols("a", SYMBOLS, known=set()) == []


async def test_market_strip_falls_back_to_daily_bars_for_indices() -> None:
    """The price board returns zeros for indices; the level comes from the daily bars."""
    from datetime import date, timedelta
    from types import SimpleNamespace

    class Quotes:
        async def get_bulk_quotes(self, tickers: list[str]) -> list[Q]:
            return [Q("VN30F1M", 1851.0, 0.0, 0.0), Q("VNINDEX", 0, 0, 0)]

    class Bars:
        async def get_candles(self, symbol, start, end):  # type: ignore[no-untyped-def]
            d = date.today()
            if symbol == "VNINDEX":
                return [
                    SimpleNamespace(date=d - timedelta(days=1), close=1734.93),
                    SimpleNamespace(date=d, close=1748.13),
                ]
            return []  # VN30 / HNX30 unavailable → skipped, never faked

    items = await market_strip(Quotes(), Bars())
    assert [i.symbol for i in items] == ["VNINDEX", "VN30F1M"]
    vni = items[0]
    assert vni.price == 1748.13
    assert vni.change == pytest.approx(13.2)
    assert vni.change_ratio == pytest.approx(13.2 / 1734.93, abs=1e-6)


async def test_market_strip_mixes_naive_quote_time_with_bar_fallback() -> None:
    """Prod 500 (17/11/2026): VN30F1M came with a naive exchange-local timestamp, the
    indices from daily bars with aware UTC — max(at) raised TypeError. Every item's
    ``at`` is now aware UTC; naive quote times are read as ICT."""
    from datetime import date, timedelta
    from types import SimpleNamespace

    naive_ict = datetime(2026, 11, 17, 13, 15)  # 13:15 ICT = 06:15 UTC

    class Quotes:
        async def get_bulk_quotes(self, tickers: list[str]) -> list[Q]:
            return [Q("VN30F1M", 1851.0, 2.0, 0.11, timestamp=naive_ict)]

    class Bars:
        async def get_candles(self, symbol, start, end):  # type: ignore[no-untyped-def]
            d = date.today()
            return [
                SimpleNamespace(date=d - timedelta(days=1), close=1700.0),
                SimpleNamespace(date=d, close=1710.0),
            ]

    items = await market_strip(Quotes(), Bars())
    assert all(i.at.tzinfo is not None for i in items)
    fut = next(i for i in items if i.symbol == "VN30F1M")
    assert fut.at == datetime(2026, 11, 17, 6, 15, tzinfo=UTC)
    assert max(i.at for i in items)  # comparable: no TypeError
