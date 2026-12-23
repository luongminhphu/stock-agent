"""Screen cache: hits skip compute, partial results are not cached, keys never mix."""

from __future__ import annotations

from typing import Any

import pytest

from src.readmodel.cache_subscriber import get_cache, invalidate_user_views
from src.readmodel.screen_cache import SCREEN_NAMESPACES, SCREEN_TTL, cached_screen


@pytest.fixture(autouse=True)
def _clean() -> None:
    for u in ("u1", "u2"):
        get_cache().invalidate_user(u)


def _counter(data: dict[str, Any], partial: list[str] | None = None) -> tuple[Any, list[int]]:
    calls = [0]

    async def compute() -> tuple[dict[str, Any], list[str]]:
        calls[0] += 1
        return dict(data), list(partial or [])

    return compute, calls


def test_ttl_values() -> None:
    assert SCREEN_TTL["screen_board"] == 60
    assert SCREEN_TTL["screen_derivatives"] == 30
    assert set(SCREEN_NAMESPACES) == set(SCREEN_TTL)


async def test_hit_skips_compute() -> None:
    compute, calls = _counter({"v": 1})
    a = await cached_screen("screen_board", "u1", compute)
    b = await cached_screen("screen_board", "u1", compute)
    assert calls == [1]
    assert a[0] == b[0] == {"v": 1}
    assert a[2] == b[2]  # generated_at is the compute time, kept on a hit


async def test_partial_not_cached() -> None:
    compute, calls = _counter({"v": 1}, ["quotes"])
    await cached_screen("screen_board", "u1", compute)
    _, partial, _ = await cached_screen("screen_board", "u1", compute)
    assert calls == [2]
    assert partial == ["quotes"]


async def test_keys_isolated() -> None:
    fpt, _ = _counter({"t": "FPT"})
    hpg, hpg_calls = _counter({"t": "HPG"})
    other, other_calls = _counter({"t": "FPT-u2"})
    await cached_screen("screen_ticker", "u1", fpt, extra="FPT")
    assert (await cached_screen("screen_ticker", "u1", hpg, extra="HPG"))[0] == {"t": "HPG"}
    assert (await cached_screen("screen_ticker", "u2", other, extra="FPT"))[0] == {"t": "FPT-u2"}
    assert hpg_calls == [1] and other_calls == [1]


async def test_invalidate_user_views_evicts_screens() -> None:
    compute, calls = _counter({"v": 1})
    await cached_screen("screen_board", "u1", compute)
    invalidate_user_views("u1")
    await cached_screen("screen_board", "u1", compute)
    assert calls == [2]


async def test_returned_copy_is_safe() -> None:
    compute, _ = _counter({"v": 1})
    data, _, _ = await cached_screen("screen_ticker", "u1", compute, extra="FPT")
    data["name"] = "changed"
    again, _, _ = await cached_screen("screen_ticker", "u1", compute, extra="FPT")
    assert "name" not in again


async def test_eviction_during_compute_is_not_recached() -> None:
    from src.readmodel.screen_cache import evict_screens

    calls = [0]

    async def compute() -> tuple[dict[str, Any], list[str]]:
        calls[0] += 1
        if calls[0] == 1:
            evict_screens()  # a write lands while this screen is still being computed
        return {"v": calls[0]}, []

    await cached_screen("screen_board", "u1", compute)
    second, _, _ = await cached_screen("screen_board", "u1", compute)
    assert calls == [2] and second == {"v": 2}
