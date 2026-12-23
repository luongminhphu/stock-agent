"""Shared pytest fixtures for all test modules.

Uses an in-memory SQLite database so tests run without a real Postgres instance.
All fixtures are async-compatible via pytest-asyncio (asyncio_mode = auto).

Design:
- Test env vars are pinned *before* ``src`` is imported so a developer's local
  ``.env`` (Postgres / dev.db / real API keys) can never leak into the suite.
- The suite shares the **application engine** (``src.platform.db.engine``) instead
  of building a second one. ``sqlite+aiosqlite:///:memory:`` uses ``StaticPool``
  (single connection), so tables created here are visible to service code that
  opens its own ``AsyncSessionLocal()`` — including the FastAPI app under test.
"""

from __future__ import annotations

import os

# --- pin test environment before importing src -----------------------------
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("MOCK_MARKET", "true")
os.environ.setdefault("MARKET_FETCH_ALWAYS", "true")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("DISCORD_TOKEN", "test-token")
os.environ.setdefault("PERPLEXITY_API_KEY", "test-key")
os.environ.setdefault("OWNER_USER_ID", "user-test-001")

import pytest  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker  # noqa: E402

import src.ai.memory.investor_profile  # noqa: E402,F401

# Import every ORM model module so Base.metadata knows all tables.
import src.ai.memory.models  # noqa: E402,F401
import src.ai.memory.user_behavior_log  # noqa: E402,F401
import src.briefing.models  # noqa: E402,F401
import src.glossary.models  # noqa: E402,F401
import src.market.models  # noqa: E402,F401
import src.platform.outbox  # noqa: E402,F401
import src.platform.scheduling  # noqa: E402,F401
import src.portfolio.models  # noqa: E402,F401
import src.thesis.models  # noqa: E402,F401
import src.watchlist.models  # noqa: E402,F401
from src.platform.db import Base  # noqa: E402
from src.platform.db import engine as _app_engine  # noqa: E402

# Safety net: never run the suite against a developer's real database by accident.
# The PostgreSQL CI leg (characterization on Postgres, plan §2.1 D-13) opts in explicitly
# with TEST_ON_POSTGRES=1 and a throwaway database.
if not str(_app_engine.url).startswith("sqlite") and os.environ.get("TEST_ON_POSTGRES") != "1":
    raise RuntimeError(  # pragma: no cover
        f"Test suite must run on SQLite in-memory, got {_app_engine.url!r}. "
        "Check DATABASE_URL / .env (set TEST_ON_POSTGRES=1 only for a disposable test DB)."
    )


@pytest.fixture(scope="session")
def engine():
    """The application engine (SQLite in-memory, StaticPool)."""
    return _app_engine


@pytest.fixture(autouse=True)
async def create_tables(engine):
    """Create all tables before each test, drop after."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    # StaticPool giữ đúng 1 aiosqlite connection cho cả suite, nhưng mỗi test chạy
    # trên event loop riêng. asyncio.Lock (_execute_mutex) của connection bind vào
    # loop ở lần tranh chấp đầu tiên → test sau tranh chấp lại sẽ gặp
    # "Lock is bound to a different event loop" (thấy trên Python 3.12, CI).
    # Dispose để test kế tiếp nhận connection mới trên loop của chính nó;
    # DB in-memory mất là chấp nhận được vì create_all chạy lại mỗi test.
    await engine.dispose()


@pytest.fixture(autouse=True)
def memory_log_in_caller_session(monkeypatch):
    """Ghi episodic memory log vào session của caller thay vì session cách ly.

    Production: MemoryService.log_interaction mở AsyncSessionLocal riêng (Postgres →
    connection riêng, không ảnh hưởng caller). Test: SQLite :memory: StaticPool chỉ có
    MỘT connection → COMMIT/ROLLBACK của session cách ly (và task _maybe_consolidate)
    sẽ nuốt transaction của test (thesis_reviews biến mất). Patch để log đi cùng
    transaction test và tắt auto-consolidation.
    """
    from src.ai.memory.memory_service import MemoryService

    async def _log_in_caller(session, entry):
        if session is None:
            return None
        return await MemoryService._do_log(session, entry)

    async def _no_consolidate(user_id: str) -> None:
        return None

    monkeypatch.setattr(MemoryService, "log_interaction", staticmethod(_log_in_caller))
    monkeypatch.setattr(MemoryService, "_maybe_consolidate", staticmethod(_no_consolidate))


@pytest.fixture
async def session(engine) -> AsyncSession:
    """Yield a fresh AsyncSession per test, rolled back after."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        yield s
        await s.rollback()


@pytest.fixture(autouse=True)
def _reset_screen_cache():  # type: ignore[no-untyped-def]
    """The v2 screen cache is process-wide: never let one test read another's screens."""
    from src.readmodel.cache_subscriber import get_cache
    from src.readmodel.screen_cache import SCREEN_NAMESPACES

    for ns in SCREEN_NAMESPACES:
        get_cache().invalidate_namespace(ns)
    yield
