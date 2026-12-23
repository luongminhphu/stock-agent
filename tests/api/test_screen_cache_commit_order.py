"""Screens are evicted only after the request's DB session has committed (D-28)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

import src.api.deps as deps


class _Session:
    def __init__(self, log: list[str]) -> None:
        self.log = log

    async def __aenter__(self) -> _Session:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        return None

    async def commit(self) -> None:
        self.log.append("commit")

    async def rollback(self) -> None:
        self.log.append("rollback")


@pytest.mark.parametrize(
    ("method", "expected"), [("POST", ["commit", "evict"]), ("GET", ["commit"])]
)
async def test_get_db_evicts_after_commit_on_writes(monkeypatch, method, expected) -> None:  # type: ignore[no-untyped-def]
    log: list[str] = []
    monkeypatch.setattr(deps, "AsyncSessionLocal", lambda: _Session(log))
    monkeypatch.setattr(deps, "evict_screens", lambda: log.append("evict"))
    gen = deps.get_db(SimpleNamespace(method=method))
    await gen.__anext__()
    with pytest.raises(StopAsyncIteration):
        await gen.__anext__()
    assert log == expected
