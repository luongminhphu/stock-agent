"""Quote service interface + domain types.

Owner: market segment.
Adapters (VNDIRECT, SSI, FireAnt, mock) implement MarketDataAdapter
and are injected into QuoteService. Wave 2 adds real adapter.
"""

import asyncio
import contextlib
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from tenacity import retry, stop_after_attempt, wait_fixed

from src.platform.logging import get_logger

_log = get_logger(__name__)

if TYPE_CHECKING:
    from src.platform.config import Settings

# ---------------------------------------------------------------------------
# Domain types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Quote:
    ticker: str
    price: float  # VND
    change: float  # absolute change
    change_pct: float  # percentage change
    volume: int  # shares traded
    value: float  # VND traded
    open: float
    high: float
    low: float
    ref_price: float  # reference (ceiling/floor base)
    ceiling: float
    floor: float
    timestamp: datetime
    # Wave C1 — giá đóng cửa chính thức của phiên (giá khớp ATC). None trong phiên
    # hoặc khi chưa chụp EOD; ngoài giờ caller ưu tiên close rồi mới tới price.
    close: float | None = None

    @property
    def settled_price(self) -> float:
        """Giá dùng cho P&L/outcome: close nếu đã chốt phiên, ngược lại price."""
        return self.close if self.close is not None else self.price

    @property
    def is_ceiling(self) -> bool:
        return self.price >= self.ceiling

    @property
    def is_floor(self) -> bool:
        return self.price <= self.floor

    @property
    def is_up(self) -> bool:
        return self.change > 0

    @property
    def is_down(self) -> bool:
        return self.change < 0

    def format_price(self) -> str:
        """Human-readable price string, e.g. '85,400'"""
        return f"{self.price:,.0f}"

    def format_change(self) -> str:
        sign = "+" if self.change >= 0 else ""
        return f"{sign}{self.change:,.0f} ({sign}{self.change_pct:.2f}%)"


# ---------------------------------------------------------------------------
# Adapter contract
# ---------------------------------------------------------------------------


class MarketDataAdapter(ABC):
    """Port that concrete market data providers must implement.

    Do NOT import this from outside the market segment.
    """

    @abstractmethod
    async def fetch_quote(self, ticker: str) -> Quote: ...

    @abstractmethod
    async def fetch_bulk_quotes(self, tickers: list[str]) -> list[Quote]: ...

    async def close(self) -> None:  # noqa: B027 — no-op mặc định là chủ ý
        """Release any held resources (e.g. httpx.AsyncClient).

        Default is a no-op so adapters with no resources (MockAdapter)
        do not need to override this method.
        Called by bootstrap.shutdown() on application teardown.
        """


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Trading hours guard
# ---------------------------------------------------------------------------

_ICT = timezone(timedelta(hours=7))  # Asia/Ho_Chi_Minh (UTC+7, no DST)


class TradingHoursGuard:
    """Check whether live market data fetches should be allowed right now.

    Rules (HOSE/HNX/UPCoM):
    - Weekdays only (Mon–Fri)
    - 09:00 – 15:15 ICT
    - market_fetch_always=True bypasses all checks (debug / backfill)
    """

    def __init__(
        self,
        open_hour: int = 9,
        open_minute: int = 0,
        close_hour: int = 15,
        close_minute: int = 15,
        always: bool = False,
    ) -> None:
        self._open = open_hour * 60 + open_minute
        self._close = close_hour * 60 + close_minute
        self._always = always

    @classmethod
    def from_settings(cls, settings: "Settings") -> "TradingHoursGuard":
        return cls(
            open_hour=settings.market_open_hour,
            open_minute=settings.market_open_minute,
            close_hour=settings.market_close_hour,
            close_minute=settings.market_close_minute,
            always=settings.market_fetch_always,
        )

    def is_market_open(self, now: datetime | None = None) -> bool:
        """Return True if live fetch is appropriate right now.

        Wave 4: delegates session rules to VNTradingCalendar (lunch break
        11:30–13:00 + public holidays), then applies the configured
        open/close bounds. The calendar owns weekday/holiday/lunch logic;
        this guard only narrows the window further when settings override
        the default 09:00–15:00.
        """
        if self._always:
            return True
        from src.market.trading_calendar import VNTradingCalendar  # noqa: PLC0415

        if not VNTradingCalendar.is_trading_now(now):
            return False
        # Settings may narrow (never widen) the calendar window.
        t = (now or datetime.now(_ICT)).astimezone(_ICT)
        minutes = t.hour * 60 + t.minute
        return self._open <= minutes <= self._close


# ---------------------------------------------------------------------------
# In-process quote cache with in-flight deduplication
# ---------------------------------------------------------------------------

_QUOTE_TTL = 3.0  # seconds — short enough for real-time feel, long enough to coalesce
_BULK_TTL = 3.0  # same for bulk
# Ngoài giờ: cache lâu hơn (giá cuối phiên — 15 phút refreshà không cần thay đổi)
_OFF_HOURS_TTL = 15 * 60.0  # 15 phút


class _QuoteCache:
    """Thread-safe (asyncio-safe) quote cache.

    Two mechanisms:
    1. TTL cache: once a ticker is fetched, callers within TTL get the cached Quote.
    2. In-flight deduplication: if a fetch for ticker T is already in progress,
       subsequent callers await the same Future instead of starting a new request.

    This prevents the thundering-herd pattern where the dashboard loads
    10 widgets simultaneously, each calling fetch_quote/fetch_bulk_quotes
    for overlapping ticker sets, causing 10x VCI HTTP requests in <100ms.
    """

    def __init__(self) -> None:
        # ticker -> (Quote, expires_at)
        self._single: dict[str, tuple[Quote, float]] = {}
        # cache key -> (list[Quote], expires_at)
        self._bulk: dict[str, tuple[list[Quote], float]] = {}
        # in-flight singles: ticker -> Future[Quote]
        self._inflight_single: dict[str, asyncio.Future[Quote]] = {}
        # in-flight bulk: cache_key -> Future[list[Quote]]
        self._inflight_bulk: dict[str, asyncio.Future[list[Quote]]] = {}
        # Persistent last-known price: survives TTL expiry (giá cuối phiên off-hours)
        self._last_known: dict[str, Quote] = {}

    @staticmethod
    def _bulk_key(tickers: list[str]) -> str:
        return ",".join(sorted(tickers))

    def get_single(self, ticker: str) -> Quote | None:
        entry = self._single.get(ticker)
        if entry and time.monotonic() < entry[1]:
            return entry[0]
        self._single.pop(ticker, None)
        return None

    def set_single(self, ticker: str, quote: Quote) -> None:
        self._single[ticker] = (quote, time.monotonic() + _QUOTE_TTL)

    def set_single_ttl(self, ticker: str, quote: Quote, ttl: float) -> None:
        quote = self._carry_close(quote)
        self._single[ticker] = (quote, time.monotonic() + ttl)
        self._last_known[ticker] = quote  # persist bên ngoài TTL

    def _carry_close(self, quote: Quote) -> Quote:
        """Wave C1: fetch live sau khi đã chụp EOD cùng ngày không được xoá close.

        VCI matchPrice sau ATC không đổi, nhưng Quote mới từ adapter có close=None;
        nếu last_known cùng ngày đã có close thì giữ lại.
        """
        if quote.close is not None:
            return quote
        prev = self._last_known.get(quote.ticker)
        if prev is None or prev.close is None:
            return quote
        if prev.timestamp.date() != quote.timestamp.date():
            return quote
        return replace(quote, close=prev.close)

    def get_bulk(self, tickers: list[str]) -> list[Quote] | None:
        key = self._bulk_key(tickers)
        entry = self._bulk.get(key)
        if entry and time.monotonic() < entry[1]:
            return entry[1][0] if False else entry[0]  # mypy workaround
        self._bulk.pop(key, None)
        return None

    def set_bulk(self, tickers: list[str], quotes: list[Quote]) -> None:
        self.set_bulk_ttl(tickers, quotes, _BULK_TTL)

    def set_bulk_ttl(self, tickers: list[str], quotes: list[Quote], ttl: float) -> None:
        key = self._bulk_key(tickers)
        self._bulk[key] = (quotes, time.monotonic() + ttl)
        # Also populate single cache from bulk result
        for q in quotes:
            q = self._carry_close(q)
            self._single[q.ticker] = (q, time.monotonic() + ttl)
            self._last_known[q.ticker] = q  # persist bên ngoài TTL

    def get_inflight_single(self, ticker: str) -> asyncio.Future[Quote] | None:
        fut = self._inflight_single.get(ticker)
        if fut is not None and not fut.done():
            return fut
        self._inflight_single.pop(ticker, None)
        return None

    def set_inflight_single(self, ticker: str, fut: asyncio.Future[Quote]) -> None:
        self._inflight_single[ticker] = fut

    def clear_inflight_single(self, ticker: str) -> None:
        self._inflight_single.pop(ticker, None)

    def get_inflight_bulk(self, tickers: list[str]) -> asyncio.Future[list[Quote]] | None:
        key = self._bulk_key(tickers)
        fut = self._inflight_bulk.get(key)
        if fut is not None and not fut.done():
            return fut
        self._inflight_bulk.pop(key, None)
        return None

    def set_inflight_bulk(self, tickers: list[str], fut: asyncio.Future[list[Quote]]) -> None:
        self._inflight_bulk[self._bulk_key(tickers)] = fut

    def clear_inflight_bulk(self, tickers: list[str]) -> None:
        self._inflight_bulk.pop(self._bulk_key(tickers), None)

    def get_last_known(self, ticker: str) -> Quote | None:
        """Return last successfully fetched Quote for ticker, regardless of TTL.

        Used as fallback when market is closed — returns giá đóng cửa cuối phiên
        instead of raising MarketClosedError.
        Returns None if ticker has never been fetched in this process lifetime.
        """
        return self._last_known.get(ticker)


# ---------------------------------------------------------------------------
# DB persistence helpers (quote cache — survives restart)
# ---------------------------------------------------------------------------


async def _persist_quotes_to_db(session_factory: Any, quotes: list["Quote"]) -> None:
    """Upsert a batch of quotes into market_quote_cache qua platform.db.upsert_rows.

    Fire-and-forget — never raises. upsert_rows sort theo ticker để mọi writer đồng
    thời (api, bot) lock row cùng thứ tự → tránh deadlock PostgreSQL.
    """
    if not quotes:
        return
    from src.market.models import MarketQuoteCache
    from src.platform.db import upsert_rows

    now = datetime.now(UTC)
    rows = [
        {
            "ticker": q.ticker.upper(),
            "price": q.price,
            "change": q.change,
            "change_pct": q.change_pct,
            "volume": q.volume,
            "value": q.value,
            "open": q.open,
            "high": q.high,
            "low": q.low,
            "ref_price": q.ref_price,
            "ceiling": q.ceiling,
            "floor": q.floor,
            "close": q.close,
            "quote_ts": q.timestamp,
            "saved_at": now,
        }
        for q in quotes
    ]
    await upsert_rows(
        session_factory,
        MarketQuoteCache,
        rows,
        conflict_columns=["ticker"],
        log_event="quote_service.persist_cache_failed",
    )


async def _load_quotes_from_db(session_factory: Any) -> list["Quote"]:
    """Load all rows from market_quote_cache and reconstruct Quote objects.

    Returns empty list on any error (warm-load is best-effort).
    """
    if session_factory is None:
        return []
    try:
        from sqlalchemy import select

        from src.market.models import MarketQuoteCache

        async with session_factory() as session:
            rows = (await session.execute(select(MarketQuoteCache))).scalars().all()
            quotes = []
            for row in rows:
                with contextlib.suppress(Exception):
                    quotes.append(_row_to_quote(row))
            _log.info("quote_service.warm_load_from_db", count=len(quotes))
            return quotes
    except Exception as exc:
        _log.warning("quote_service.warm_load_failed", error=str(exc))
        return []


def _row_to_quote(row: Any) -> "Quote":
    return Quote(
        ticker=row.ticker,
        price=row.price,
        change=row.change,
        change_pct=row.change_pct,
        volume=row.volume,
        value=row.value,
        open=row.open,
        high=row.high,
        low=row.low,
        ref_price=row.ref_price,
        ceiling=row.ceiling,
        floor=row.floor,
        close=getattr(row, "close", None),
        timestamp=row.quote_ts,
    )


async def _load_fresh_quotes_from_db(
    session_factory: Any, tickers: list[str], max_age_secs: float
) -> dict[str, "Quote"]:
    """S-21: quotes another process (or this one) fetched within ``max_age_secs``.

    Reads market_quote_cache rows with ``saved_at >= now - max_age`` (PK lookup by
    ticker). Best effort: any error → ``{}`` and the caller fetches live.
    """
    if session_factory is None or max_age_secs <= 0 or not tickers:
        return {}
    try:
        from sqlalchemy import select  # noqa: PLC0415

        from src.market.models import MarketQuoteCache  # noqa: PLC0415

        cutoff = datetime.now(UTC) - timedelta(seconds=max_age_secs)
        async with session_factory() as session:
            rows = (
                (
                    await session.execute(
                        select(MarketQuoteCache).where(
                            MarketQuoteCache.ticker.in_(sorted(set(tickers))),
                            MarketQuoteCache.saved_at >= cutoff,
                        )
                    )
                )
                .scalars()
                .all()
            )
        out: dict[str, Quote] = {}
        for row in rows:
            with contextlib.suppress(Exception):
                out[row.ticker.upper()] = _row_to_quote(row)
        return out
    except Exception as exc:
        _log.warning("quote_service.shared_store_read_failed", error=str(exc))
        return {}


class QuoteServiceNotConfiguredError(Exception):
    """Raised when QuoteService is called without an adapter (Wave 1 stub)."""


@dataclass(frozen=True)
class EodCloseResult:
    """Kết quả một lần chụp giá đóng cửa (Wave C1)."""

    session_date: str
    requested: int
    captured: int
    no_match: list[str]  # mã không có khớp trong phiên → giữ close cũ / không ghi
    error: str | None = None
    # Mã thuộc sàn chưa chốt giá đóng cửa tại thời điểm chạy (VD UPCoM trước 15:00)
    # → caller chạy lại sau. Chỉ có giá trị khi gọi với `now`.
    pending: list[str] = field(default_factory=list)
    # Mã có bất thường khi đối soát (lệch nến chính thức / nguồn đối chứng / bước giá)
    flagged: dict[str, list[str]] = field(default_factory=dict)
    # Mã được chốt theo nến ngày chính thức (thay vì bảng giá nguồn chính)
    from_candle: int = 0


class MarketClosedError(Exception):
    """Raised when a live fetch is requested outside trading hours.

    Callers (readmodel enrichment, ChainedAdapter users) should catch
    this and return stale/cached data gracefully rather than showing an error.
    """


class QuoteService:
    """Public quote service used by watchlist, briefing, bot, and api segments.

    Inject a MarketDataAdapter at startup (Wave 2).
    In Wave 1, all calls raise QuoteServiceNotConfiguredError.

    Cache layer (added to prevent VCI/VNDirect 429):
    - TTL 3s: callers within 3s of last successful fetch get cached Quote.
    - In-flight dedup: concurrent callers for same ticker share 1 HTTP request.
    """

    def __init__(
        self,
        adapter: MarketDataAdapter | None = None,
        guard: TradingHoursGuard | None = None,
        session_factory: Any = None,
        *,
        shared_max_age_secs: float = 0.0,
    ) -> None:
        self._adapter = adapter
        self._cache = _QuoteCache()
        self._guard = guard or TradingHoursGuard()  # default: standard HOSE hours
        self._session_factory = session_factory  # None → no DB persistence
        # S-21 (docs/architecture/adr-0001-shared-quote-store.md): > 0 → before a live fetch, reuse quotes
        # any process saved to market_quote_cache within this many seconds, so the
        # API and bot processes stop fetching the same tickers twice. 0 = off.
        self._shared_max_age = shared_max_age_secs

    async def warm_load(self) -> int:
        """Load last-known quotes from DB into _cache._last_known.

        Called once at bootstrap (_warm_up_persisted_stores) before any scheduler
        fires. Ensures dashboard shows last session's closing prices after restart.

        Returns number of tickers loaded. Safe to call multiple times.
        """
        quotes = await _load_quotes_from_db(self._session_factory)
        for q in quotes:
            self._cache._last_known[q.ticker.upper()] = q
        return len(quotes)

    def _ttl_for_now(self) -> float:
        """Short TTL during trading hours, long TTL outside."""
        return _QUOTE_TTL if self._guard.is_market_open() else _OFF_HOURS_TTL

    def _require_adapter(self) -> MarketDataAdapter:
        if self._adapter is None:
            raise QuoteServiceNotConfiguredError(
                "No market data adapter configured. Wire an adapter in Wave 2."
            )
        return self._adapter

    # Wave 8.6 - mot lan retry ngan cho fetch gia live truoc khi coi la
    # fail han va roi ve gia cu (price_stale=True). ChainedAdapter da thu
    # primary roi secondary 1 luot, nhung khong retry khi loi thoang qua
    # (timeout/5xx) - decorator nay cho ca chuoi (ca 2 provider) thu lai
    # them 1 lan truoc khi raise thuc su. KHONG bao guard/cache/dedup o
    # tren - chi bao loi goi adapter thuan tuy.
    @retry(stop=stop_after_attempt(2), wait=wait_fixed(0.4), reraise=True)
    async def _fetch_quote_retrying(self, sym: str) -> Quote:
        return await self._require_adapter().fetch_quote(sym)

    @retry(stop=stop_after_attempt(2), wait=wait_fixed(0.4), reraise=True)
    async def _fetch_bulk_retrying(self, syms: list[str]) -> list[Quote]:
        return await self._require_adapter().fetch_bulk_quotes(syms)

    async def get_quote(self, ticker: str) -> Quote:
        sym = ticker.upper()

        # 1. TTL cache hit
        cached = self._cache.get_single(sym)
        if cached is not None:
            return cached

        # 2. Outside trading hours — try last_known first, then raise
        if not self._guard.is_market_open():
            last = self._cache.get_last_known(sym)
            if last is not None:
                return last  # giá đóng cửa cuối phiên, caller nhận biết qua price_stale
            raise MarketClosedError(
                f"Market is closed — no live quote and no cached price for {sym}. "
                "Use MARKET_FETCH_ALWAYS=true to bypass."
            )

        # 3. In-flight dedup: join existing request if one is running
        inflight = self._cache.get_inflight_single(sym)
        if inflight is not None:
            return await asyncio.shield(inflight)

        # 4. Start new fetch, register as in-flight
        loop = asyncio.get_event_loop()
        fut: asyncio.Future[Quote] = loop.create_future()
        self._cache.set_inflight_single(sym, fut)
        try:
            ttl = self._ttl_for_now()
            shared = await self._read_shared_store([sym])
            if sym in shared:
                # Served from the shared store: cache in-process, do NOT re-persist
                # (re-saving would refresh saved_at and keep the row "fresh" forever).
                self._cache.set_single_ttl(sym, shared[sym], ttl)
                quote = self._cache.get_last_known(sym) or shared[sym]
                fut.set_result(quote)
                return quote
            quote = await self._fetch_quote_retrying(sym)
            self._cache.set_single_ttl(sym, quote, ttl)
            quote = self._cache.get_last_known(sym) or quote  # Wave C1: giữ close cùng ngày
            # Persist last-known to DB — fire-and-forget, never blocks caller
            asyncio.create_task(
                _persist_quotes_to_db(self._session_factory, [quote]),
                name="quote_cache_persist_single",
            )
            fut.set_result(quote)
            return quote
        except Exception as exc:
            if not fut.done():
                fut.set_exception(exc)
            raise
        finally:
            self._cache.clear_inflight_single(sym)

    async def capture_eod_close(
        self,
        tickers: list[str],
        *,
        now: datetime | None = None,
        reconciler: Any = None,
        exchange_of: Any = None,
    ) -> EodCloseResult:
        """Chụp giá đóng cửa chính thức sau ATC cho một tập mã (Wave C1).

        Gọi bởi bot.EodCloseCaptureScheduler ~14:50 ICT. Khác get_bulk_quotes:
        - KHÔNG qua guard giờ giao dịch (14:50–15:15 vẫn trong guard, nhưng
          catch-up sau 15:15 phải fetch được).
        - Quote trả về được gắn close=price, ghi đè last_known và persist DB,
          để mọi consumer ngoài giờ (EOD snapshot 15:20, outcome filler, dashboard)
          đọc đúng giá ATC thay vì giá khớp lần fetch cuối trong phiên.
        - Mã volume == 0 (không khớp cả phiên) → không gắn close, giữ last_known.
        Không raise; lỗi adapter trả về trong EodCloseResult.error.

        Đồng nhất với CTCK:
        - `now`: chỉ chốt mã thuộc sàn đã đóng giá tại thời điểm này (HOSE/HNX sau
          14:45, UPCoM sau 15:00 — xem price_rules); mã còn lại vào `pending`.
          None → caller khẳng định mọi sàn đã đóng (không lọc).
        - `reconciler`: SessionPriceReconciler — chốt open/close theo nến ngày chính
          thức, đối chứng nguồn thứ hai, chuẩn hoá bước giá. None → close = giá khớp.
        """
        syms = sorted({t.upper().strip() for t in tickers if t and t.strip()})
        session_day = (now or datetime.now(_ICT)).astimezone(_ICT).date()
        today = session_day.isoformat()
        if not syms:
            return EodCloseResult(session_date=today, requested=0, captured=0, no_match=[])
        pending: list[str] = []
        if now is not None:
            from src.market.price_reconciliation import exchange_for  # noqa: PLC0415
            from src.market.price_rules import is_session_closed  # noqa: PLC0415

            lookup = exchange_of or exchange_for
            ready = [s for s in syms if is_session_closed(lookup(s), now)]
            pending = [s for s in syms if s not in ready]
            if not ready:
                return EodCloseResult(
                    session_date=today,
                    requested=len(syms),
                    captured=0,
                    no_match=[],
                    pending=pending,
                )
            syms = ready
        try:
            fetched = await self._fetch_bulk_retrying(syms)
        except Exception as exc:
            _log.warning("quote_service.eod_close.fetch_failed", count=len(syms), error=str(exc))
            return EodCloseResult(
                session_date=today,
                requested=len(syms) + len(pending),
                captured=0,
                no_match=[],
                error=str(exc),
                pending=pending,
            )
        traded: list[Quote] = []
        no_match: list[str] = []
        for q in fetched:
            if q.volume <= 0:
                no_match.append(q.ticker)
                continue
            traded.append(q)
        flagged: dict[str, list[str]] = {}
        from_candle = 0
        if reconciler is not None and traded:
            try:
                closed, checks = await reconciler.reconcile(traded, session_day)
                flagged = {c.ticker: list(c.flags) for c in checks if c.flags}
                from_candle = sum(1 for c in checks if c.source == "candle")
            except Exception as exc:  # noqa: BLE001 — đối soát lỗi không được chặn chốt giá
                _log.warning("quote_service.eod_close.reconcile_failed", error=str(exc))
                closed = [replace(q, close=q.price) for q in traded]
        else:
            closed = [replace(q, close=q.price) for q in traded]
        if closed:
            self._cache.set_bulk_ttl([q.ticker for q in closed], closed, _OFF_HOURS_TTL)
            await _persist_quotes_to_db(self._session_factory, closed)
        _log.info(
            "quote_service.eod_close.captured",
            session_date=today,
            requested=len(syms),
            captured=len(closed),
            no_match=len(no_match),
            pending=len(pending),
            flagged=len(flagged),
            from_candle=from_candle,
        )
        return EodCloseResult(
            session_date=today,
            requested=len(syms) + len(pending),
            captured=len(closed),
            no_match=no_match,
            pending=pending,
            flagged=flagged,
            from_candle=from_candle,
        )

    async def get_bulk_quotes(self, tickers: list[str]) -> list[Quote]:
        syms = [t.upper() for t in tickers]

        # 1. TTL cache hit (exact same sorted set)
        cached_bulk = self._cache.get_bulk(syms)
        if cached_bulk is not None:
            return cached_bulk

        # 2. Outside trading hours — try last_known per ticker, then raise
        if not self._guard.is_market_open():
            last_quotes = [self._cache.get_last_known(s) for s in syms]
            if all(q is not None for q in last_quotes):
                return [q for q in last_quotes if q is not None]
            # partial hit: return what we have, raise only if nothing at all
            known = [q for q in last_quotes if q is not None]
            if known:
                return known
            raise MarketClosedError(
                f"Market is closed — no live quotes and no cached prices for {syms}. "
                "Use MARKET_FETCH_ALWAYS=true to bypass."
            )

        # 3. In-flight dedup
        inflight = self._cache.get_inflight_bulk(syms)
        if inflight is not None:
            return await asyncio.shield(inflight)

        # 4. Start new fetch
        loop = asyncio.get_event_loop()
        fut: asyncio.Future[list[Quote]] = loop.create_future()
        self._cache.set_inflight_bulk(syms, fut)
        try:
            ttl = self._ttl_for_now()
            shared = await self._read_shared_store(syms)
            missing = [s for s in syms if s not in shared] if shared else syms
            fetched = await self._fetch_bulk_retrying(missing) if missing else []
            quotes = [*shared.values(), *fetched]
            self._cache.set_bulk_ttl(syms, quotes, ttl)
            quotes = [self._cache.get_last_known(q.ticker) or q for q in quotes]  # Wave C1
            # Persist last-known to DB — fire-and-forget, never blocks caller.
            # Only what was fetched live: shared-store rows keep their saved_at.
            to_persist = [q for q in quotes if q.ticker.upper() not in shared] if shared else quotes
            if to_persist:
                asyncio.create_task(
                    _persist_quotes_to_db(self._session_factory, to_persist),
                    name="quote_cache_persist",
                )
            if shared:
                _log.debug("quote_service.shared_store_hit", hits=len(shared), live=len(missing))
            fut.set_result(quotes)
            return quotes
        except Exception as exc:
            if not fut.done():
                fut.set_exception(exc)
            raise
        finally:
            self._cache.clear_inflight_bulk(syms)

    async def _read_shared_store(self, syms: list[str]) -> dict[str, Quote]:
        """Fresh quotes from market_quote_cache (S-21); ``{}`` when disabled."""
        if self._shared_max_age <= 0:
            return {}
        return await _load_fresh_quotes_from_db(self._session_factory, syms, self._shared_max_age)

    def is_market_open(self) -> bool:
        """Expose guard state — consumed by PnlService via QuoteServiceProtocol."""
        return self._guard.is_market_open()

    async def close(self) -> None:
        """Forward close to the underlying adapter. Safe to call even if no adapter."""
        if self._adapter is not None:
            await self._adapter.close()
