"""D-30 — market in-process caches are bounded LRUs (no wholesale clear, hot keys stay)."""

from __future__ import annotations

from datetime import date

import pytest

from src.market.baserate import _LRUCache
from src.market.ohlcv_service import _CandleCache


def test_lru_evicts_least_recently_used_not_everything() -> None:
    cache: _LRUCache[str] = _LRUCache(3)
    for k in ("a", "b", "c"):
        cache.put((k,), k.upper())
    assert cache.get(("a",)) == "A"  # a becomes most recent

    cache.put(("d",), "D")  # evicts b only (was: whole cache cleared)

    assert len(cache) == 3
    assert cache.get(("b",)) is None
    assert [cache.get((k,)) for k in ("a", "c", "d")] == ["A", "C", "D"]


def test_lru_put_existing_key_refreshes_without_growth() -> None:
    cache: _LRUCache[int] = _LRUCache(2)
    cache.put(("x",), 1)
    cache.put(("y",), 2)
    cache.put(("x",), 3)
    cache.put(("z",), 4)  # evicts y (x was refreshed)
    assert cache.get(("x",)) == 3 and cache.get(("y",)) is None and len(cache) == 2


@pytest.mark.anyio
async def test_candle_cache_keeps_recently_hit_key() -> None:
    cache = _CandleCache(max_entries=2)
    calls: list[str] = []

    def key(sym: str) -> tuple[str, date, date, str]:
        return (sym, date(2025, 1, 1), date(2025, 12, 31), "1D")

    def fetcher(sym: str):
        async def _fetch() -> list[object]:
            calls.append(sym)
            return [sym]

        return _fetch

    async def get(sym: str) -> list[object]:
        return await cache.get_or_fetch(key(sym), fetcher(sym), lambda _c: 3600.0)  # type: ignore[arg-type]

    await get("HPG")
    await get("FPT")
    await get("HPG")  # hit → HPG most recent
    await get("VCB")  # evicts FPT (LRU), not HPG (FIFO would evict HPG)
    await get("HPG")  # still cached

    assert calls == ["HPG", "FPT", "VCB"]
    assert cache.stats()["entries"] == 2
