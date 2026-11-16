"""D-21 — one failing readmodel source must not poison the shared session.

On PostgreSQL a failed statement aborts the whole transaction (InFailedSqlTransaction),
so every later query in the same request failed too. Each optional source now runs in a
SAVEPOINT. SQLite never showed the bug; the PostgreSQL leg runs when TEST_PG_URL is set
(the CI characterization-on-Postgres job sets it).
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.readmodel.today_loop_digest import _safe

URLS = ["sqlite+aiosqlite:///:memory:"] + (
    [os.environ["TEST_PG_URL"]] if os.environ.get("TEST_PG_URL") else []
)


@pytest.mark.anyio
@pytest.mark.parametrize("url", URLS)
async def test_failed_source_is_isolated(url: str) -> None:
    engine = create_async_engine(url)
    try:
        async with async_sessionmaker(engine)() as session:
            await session.execute(text("SELECT 1"))
            stale: list[str] = []
            bad = await _safe(
                session.execute(text("SELECT * FROM no_such_table")),
                "bad",
                stale,
                session=session,
            )
            assert bad is None and stale == ["bad"]
            # the next source still works in the same transaction
            assert (await session.execute(text("SELECT 2"))).scalar() == 2
    finally:
        await engine.dispose()
