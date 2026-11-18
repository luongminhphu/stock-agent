"""Application bootstrap — run once at startup.

Owner: platform segment.
Called by both API lifespan and bot on_ready.

Guarantees:
    - Idempotent: safe to call multiple times (singletons are initialised only once).
    - Fast in test environment: mock adapter selected, no real HTTP clients.
    - All get_*() raise RuntimeError if called before bootstrap().

Lifecycle:
    await bootstrap()   — call on startup (API lifespan / bot on_ready)
    await shutdown()    — call on teardown (API lifespan / bot on_close)
"""

from __future__ import annotations

from typing import Any, cast

from src.platform.container import AppContainer
from src.platform.logging import configure_logging, get_logger

logger = get_logger(__name__)

container = AppContainer()


async def bootstrap() -> None:
    """Initialise all application singletons. Idempotent."""
    configure_logging()

    if container.quote_service is None:
        from src.market.adapters.factory import build_adapter
        from src.market.quote_service import QuoteService, TradingHoursGuard
        from src.platform.config import get_settings
        from src.platform.db import AsyncSessionLocal as _QS_SessionLocal

        _settings = get_settings()
        _guard = TradingHoursGuard.from_settings(_settings)
        container.quote_service = QuoteService(
            build_adapter(),
            guard=_guard,
            session_factory=_QS_SessionLocal,
            shared_max_age_secs=_settings.quote_shared_max_age_secs,
        )
        logger.info("platform.bootstrap.quote_service_ready")

    if container.market_regime_service is None:
        from src.market.market_regime import MarketRegimeService
        from src.market.quote_service import QuoteService as _QuoteService

        # Singleton so the 3-minute TTL cache in MarketRegimeService is
        # actually shared across /pretrade calls instead of being rebuilt
        # (and re-fetched) on every command invocation.
        container.market_regime_service = MarketRegimeService(
            cast(_QuoteService, container.quote_service)
        )
        logger.info("platform.bootstrap.market_regime_service_ready")

    # ── SymbolRegistry: dynamic engine init (HTTP + DB, async) ────────────────
    # Always runs on first bootstrap — idempotent within TTL window.
    # Runs after quote_service so session_factory is safely importable.
    from src.market.registry import registry as _symbol_registry
    from src.platform.config import get_settings as _get_settings
    from src.platform.db import AsyncSessionLocal as _AsyncSessionLocal

    _reg_settings = _get_settings()
    if _reg_settings.is_test or _reg_settings.mock_market:
        # Test / mock mode: khong goi vnstock (HTTP ~30s khi khong co mang);
        # registry chay tren _STATIC_SEED — du cho HPG/VCB/VNM/... trong tests.
        logger.info(
            "platform.bootstrap.symbol_registry_static_only",
            size=_symbol_registry.size(),
            environment=_reg_settings.environment,
            mock_market=_reg_settings.mock_market,
        )
    else:
        from src.readmodel.universe_query import make_known_tickers_provider

        await _symbol_registry.initialize(
            known_tickers_provider=make_known_tickers_provider(_AsyncSessionLocal)
        )
        logger.info(
            "platform.bootstrap.symbol_registry_ready",
            size=_symbol_registry.size(),
        )

    if container.ohlcv_service is None:
        from src.market.adapters.vci_ohlcv import VCIOHLCVAdapter
        from src.market.candle_store import PersistentOHLCVAdapter
        from src.market.ohlcv_service import OHLCVService

        # Lịch sử nến lưu DB — mỗi ngày chỉ tải phần còn thiếu từ API của CTCK
        container.ohlcv_service = OHLCVService(
            adapter=PersistentOHLCVAdapter(VCIOHLCVAdapter(), _AsyncSessionLocal)
        )
        logger.info("platform.bootstrap.ohlcv_service_ready")

    if container.stats_service is None:
        from src.market.fundamentals import default_fundamentals
        from src.market.stats_service import StatsService

        # Statistics over the same persistent candle store; one in-process result cache.
        container.stats_service = StatsService(
            container.ohlcv_service,  # type: ignore[arg-type]
            session_factory=_AsyncSessionLocal,
            registry=_symbol_registry,
            fundamentals=default_fundamentals(),
        )
        logger.info("platform.bootstrap.stats_service_ready")

    if container.ticker_context_service is None:
        from src.market.ticker_context import TickerContextService

        container.ticker_context_service = TickerContextService(
            quote_service=container.quote_service,  # type: ignore[arg-type]
            ohlcv_service=container.ohlcv_service,  # type: ignore[arg-type]
        )
        logger.info("platform.bootstrap.ticker_context_service_ready")

    if container.ai_client is None:
        from src.ai.client import AIClient
        from src.platform.config import settings

        container.ai_client = AIClient(api_key=settings.perplexity_api_key.get_secret_value())
        logger.info("platform.bootstrap.ai_client_ready")

    if container.thesis_review_agent is None:
        from src.ai.agents.thesis_review import ThesisReviewAgent

        container.thesis_review_agent = ThesisReviewAgent(client=container.ai_client)  # type: ignore[arg-type]
        logger.info("platform.bootstrap.thesis_review_agent_ready")

    if container.thesis_suggest_agent is None:
        from src.ai.agents.suggest_agent import ThesisSuggestAgent

        container.thesis_suggest_agent = ThesisSuggestAgent(client=container.ai_client)  # type: ignore[arg-type]
        logger.info("platform.bootstrap.thesis_suggest_agent_ready")

    if container.briefing_agent is None:
        from src.ai.agents.briefing import BriefingAgent

        container.briefing_agent = BriefingAgent(client=container.ai_client)  # type: ignore[arg-type]
        logger.info("platform.bootstrap.briefing_agent_ready")

    if container.pretrade_agent is None:
        from src.ai.agents.pretrade import PreTradeAgent

        container.pretrade_agent = PreTradeAgent(client=container.ai_client)  # type: ignore[arg-type]
        logger.info("platform.bootstrap.pretrade_agent_ready")

    if container.replay_agent is None:
        from src.ai.agents.replay import ReplayAgent

        container.replay_agent = ReplayAgent(ai_client=container.ai_client)  # type: ignore[arg-type]
        logger.info("platform.bootstrap.replay_agent_ready")

    if container.snapshot_scheduler is None:
        from src.market.snapshot_scheduler import SnapshotScheduler
        from src.platform.db import AsyncSessionLocal

        if container.session_factory is None:
            container.session_factory = AsyncSessionLocal
            logger.info("platform.bootstrap.session_factory_cached")

        from src.thesis.snapshot_job import run_snapshot_job

        _qs = container.quote_service
        container.snapshot_scheduler = SnapshotScheduler(
            job=lambda: run_snapshot_job(_qs, AsyncSessionLocal),
        )
        logger.info("platform.bootstrap.snapshot_scheduler_ready")

    if container.session_factory is None:
        from src.platform.db import AsyncSessionLocal

        container.session_factory = AsyncSessionLocal
        logger.info("platform.bootstrap.session_factory_cached")

    if container.pnl_service_class is None:
        from src.portfolio.pnl_service import PnlService

        container.pnl_service_class = PnlService
        logger.info("platform.bootstrap.pnl_service_ready")

    if container.ai_context_sources is None:
        container.ai_context_sources = _build_ai_context_sources()
        logger.info("platform.bootstrap.ai_context_sources_ready")

    if container.investor_profile_service is None:
        from src.ai.memory.investor_profile import InvestorProfileService
        from src.platform.config import settings

        user_id = getattr(settings, "scheduler_user_id", None)
        if user_id:
            container.investor_profile_service = (InvestorProfileService, str(user_id))
            logger.info(
                "platform.bootstrap.investor_profile_service_ready",
                user_id=str(user_id),
            )
        else:
            logger.warning(
                "platform.bootstrap.investor_profile_service_skipped",
                reason="scheduler_user_id not configured",
            )

    if container.memory_consolidator is None:
        from src.ai.memory.consolidator import MemoryConsolidator
        from src.platform.config import settings

        user_id = getattr(settings, "scheduler_user_id", None)
        if user_id:
            container.memory_consolidator = MemoryConsolidator(
                client=container.ai_client,  # type: ignore[arg-type]
                user_id=str(user_id),
            )
            logger.info(
                "platform.bootstrap.memory_consolidator_ready",
                user_id=str(user_id),
            )
        else:
            logger.warning(
                "platform.bootstrap.memory_consolidator_skipped",
                reason="scheduler_user_id not configured",
            )

    # ── W1: RecentReviewsStore (readmodel) ──────────────────────────────────
    if container.recent_reviews_store is None:
        from src.platform.db import AsyncSessionLocal
        from src.readmodel.recent_reviews_store import RecentReviewsStore

        container.recent_reviews_store = RecentReviewsStore(
            session_factory=AsyncSessionLocal,
        )
        logger.info("platform.bootstrap.recent_reviews_store_ready")

    # ── W3: PortfolioQueryAdapter (readmodel) ──────────────────────────────
    if container.portfolio_query_adapter is None:
        from src.platform.db import AsyncSessionLocal
        from src.readmodel.portfolio_query_service import PortfolioQueryAdapter

        container.portfolio_query_adapter = PortfolioQueryAdapter(
            session_factory=AsyncSessionLocal,
        )
        logger.info("platform.bootstrap.portfolio_query_adapter_ready")

    # ── Event Bus + subscribers (start bus FIRST) ───────────────────────────
    from src.platform.event_bus import get_event_bus

    bus = get_event_bus()
    await bus.start()
    logger.info("platform.bootstrap.event_bus_ready")

    # ── Wave 3 (readmodel): cache invalidation hooks ─────────────────────────
    from src.readmodel import CacheSubscriber

    CacheSubscriber.register()
    logger.info("platform.bootstrap.cache_subscriber_ready")

    # ── Wave D.1: Warm-up all persisted in-memory stores from DB ─────────────
    # Run after all stores are initialised and before any scheduler fires.
    # Gives agents & briefing context from the last cycle without waiting for
    # the first scheduler run post-restart.
    await _warm_up_persisted_stores(session_factory=container.session_factory)

    if container.thesis_review_listener is None:
        from src.platform.db import AsyncSessionLocal
        from src.thesis.thesis_review_listener import ThesisReviewListener

        container.thesis_review_listener = ThesisReviewListener(
            session_factory=AsyncSessionLocal,
            review_agent=container.thesis_review_agent,
            quote_service=container.quote_service,
            ticker_context_service=container.ticker_context_service,
        )
        container.thesis_review_listener.register()
        logger.info("platform.bootstrap.thesis_review_listener_ready")

    if container.briefing_listener is None:
        from src.bot.brief_delivery import DiscordBriefDelivery
        from src.briefing.briefing_listener import BriefingListener
        from src.platform.config import settings

        user_id = getattr(settings, "scheduler_user_id", None)
        if user_id:
            morning_id = getattr(settings, "morning_channel_id", None)
            eod_id = getattr(settings, "eod_channel_id", None)
            container.briefing_listener = BriefingListener(
                user_id=str(user_id),
                delivery=DiscordBriefDelivery(
                    morning_channel_id=int(morning_id) if morning_id else None,
                    eod_channel_id=int(eod_id) if eod_id else None,
                ),
            )
            container.briefing_listener.register()
            logger.info(
                "platform.bootstrap.briefing_listener_ready",
                user_id=str(user_id),
            )
        else:
            logger.warning(
                "platform.bootstrap.briefing_listener_skipped",
                reason="scheduler_user_id not configured",
            )

    # ── Wave E: PostMortemService + MemoryInjectionListener ─────────────────
    if container.post_mortem_service is None:
        from src.ai.agents.post_mortem import PostMortemAgent
        from src.platform.db import AsyncSessionLocal
        from src.thesis.post_mortem_service import PostMortemService

        container.post_mortem_service = PostMortemService(
            agent=PostMortemAgent(container.ai_client),  # type: ignore[arg-type]
            session_factory=AsyncSessionLocal,
        )
        container.post_mortem_service.register()
        logger.info("platform.bootstrap.post_mortem_service_ready")

    if container.memory_injection_listener is None:
        from src.ai.memory_injection_listener import MemoryInjectionListener
        from src.platform.db import AsyncSessionLocal

        container.memory_injection_listener = MemoryInjectionListener(
            session_factory=AsyncSessionLocal,
        )
        container.memory_injection_listener.register()
        logger.info("platform.bootstrap.memory_injection_listener_ready")

    # ── core: EngineFeedbackListener ────────────────────────────────────────
    # ── core: UserActionFeedbackListener — closes the feedback loop ──────────
    if container.user_action_listener is None:
        from src.core.user_action_listener import UserActionFeedbackListener

        container.user_action_listener = UserActionFeedbackListener()
        container.user_action_listener.register()
        logger.info("platform.bootstrap.user_action_listener_ready")

    # ── ai.memory: FeedbackLedgerSubscriber — S6 ledger hợp nhất (Wave E3a) ──
    if container.feedback_ledger_subscriber is None:
        from src.ai.memory.feedback_ledger import FeedbackLedgerSubscriber

        container.feedback_ledger_subscriber = FeedbackLedgerSubscriber()
        container.feedback_ledger_subscriber.register()
        logger.info("platform.bootstrap.feedback_ledger_subscriber_ready")

    # ── watchlist: ProactiveWatchListener — closes the proactive watch chain ─
    # ProactiveWatchScheduler (bot) fires ProactiveWatchRequestedEvent 3x/day
    # (09:15 / 11:15 / 14:15 ICT). Without this registration the event bus
    # silently drops every request and no intraday proactive alert is ever sent.
    if container.proactive_watch_listener is None:
        from src.platform.db import AsyncSessionLocal
        from src.watchlist.proactive_watch_listener import ProactiveWatchListener

        container.proactive_watch_listener = ProactiveWatchListener(
            quote_service=container.quote_service,
            session_factory=AsyncSessionLocal,
            ticker_context_service=container.ticker_context_service,
        )
        container.proactive_watch_listener.register()
        logger.info("platform.bootstrap.proactive_watch_listener_ready")

    logger.info("platform.bootstrap.complete")


def _build_ai_context_sources() -> Any:
    """Wire the domain read-ports the ai segment consumes (contract ``ai-no-domain``).

    ai declares the Protocols (``ai.context_ports``); thesis/portfolio implement them
    without importing ai. Only bootstrap may know both sides. Providers are stateless.
    """
    from src.ai.context_ports import DomainContextSources
    from src.portfolio.ai_context import PortfolioAIContextSource
    from src.thesis.ai_context import ThesisAIContextSource

    return DomainContextSources(
        thesis=ThesisAIContextSource(),
        portfolio=PortfolioAIContextSource(),
    )


async def _warm_up_persisted_stores(session_factory: Any) -> None:
    """Load all persisted in-memory stores from DB on startup.

    Called once after all singletons are ready and before any scheduler fires.
    Failures are logged and swallowed — warm-up is best-effort; stores fall
    back gracefully to cold-start behaviour if DB is unavailable at boot.
    """
    del session_factory  # giữ chữ ký; các store còn lại tự lấy session

    # QuoteService — warm _last_known from DB (chống N/A sau restart)
    try:
        qs = get_quote_service()
        if hasattr(qs, "warm_load"):
            n = await qs.warm_load()
            logger.info("bootstrap.warm_up.quote_cache", loaded=n)
    except Exception as exc:
        logger.warning("bootstrap.warm_up.quote_cache_failed", error=str(exc))

    logger.info("bootstrap.warm_up.complete")


SHUTDOWN_DRAIN_S = 10.0


async def shutdown() -> None:
    """Gracefully release resources held by singletons (S-05).

    Order: stop producers (snapshot scheduler), drain the event bus so queued events
    (post-mortem, memory writes…) are handled, then close the AI client's HTTP pool.
    Every step is best-effort; one failure never blocks the next.
    """
    import asyncio  # noqa: PLC0415

    from src.platform.event_bus import get_event_bus  # noqa: PLC0415

    if container.snapshot_scheduler is not None:
        try:
            await container.snapshot_scheduler.stop()  # type: ignore[attr-defined]
            logger.info("platform.shutdown.snapshot_scheduler_stopped")
        except Exception as exc:
            logger.warning("platform.shutdown.snapshot_scheduler_failed", error=str(exc))

    try:
        await asyncio.wait_for(get_event_bus().stop(), timeout=SHUTDOWN_DRAIN_S)
        logger.info("platform.shutdown.event_bus_drained")
    except TimeoutError:
        logger.warning("platform.shutdown.event_bus_drain_timeout", seconds=SHUTDOWN_DRAIN_S)
    except Exception as exc:
        logger.warning("platform.shutdown.event_bus_failed", error=str(exc))

    client = container.ai_client
    if client is not None and hasattr(client, "aclose"):
        try:
            await client.aclose()
            logger.info("platform.shutdown.ai_client_closed")
        except Exception as exc:
            logger.warning("platform.shutdown.ai_client_failed", error=str(exc))


# ---------------------------------------------------------------------------
# Getters — raise RuntimeError if called before bootstrap()
# ---------------------------------------------------------------------------


def get_quote_service() -> Any:
    return container.require("quote_service")


def get_ohlcv_service() -> Any:
    return container.require("ohlcv_service")


def get_stats_service() -> Any:
    """``market.stats_service.StatsService`` (the only entry point for statistics)."""
    return container.require("stats_service")


def build_corporate_action_sync_job(monitor: Any | None = None) -> Any:
    """``market.jobs.CorporateActionSyncJob`` over the known tickers (holdings, watchlist,
    plans). The bot registers it at 17:30 ICT (``JOB_CORPORATE_ACTIONS_SYNC``)."""
    from src.market.jobs import CorporateActionSyncJob
    from src.platform.db import AsyncSessionLocal
    from src.readmodel.universe_query import make_known_tickers_provider

    return CorporateActionSyncJob(
        make_known_tickers_provider(AsyncSessionLocal), AsyncSessionLocal, monitor=monitor
    )


def get_ticker_context_service() -> Any:
    return container.require("ticker_context_service")


def get_market_regime_service() -> Any:
    return container.require("market_regime_service")


def get_ai_client() -> Any:
    return container.require("ai_client")


def get_thesis_review_agent() -> Any:
    return container.require("thesis_review_agent")


def get_thesis_suggest_agent() -> Any:
    return container.require("thesis_suggest_agent")


def get_briefing_agent() -> Any:
    return container.require("briefing_agent")


def get_pretrade_agent() -> Any:
    return container.require("pretrade_agent")


def get_replay_agent() -> Any:
    return container.require("replay_agent")


def get_snapshot_scheduler() -> Any:
    return container.require("snapshot_scheduler")


def get_pnl_service_class() -> Any:
    return container.require("pnl_service_class")


def get_pnl_service() -> Any:
    """Alias for get_pnl_service_class() — returns the PnlService class."""
    return get_pnl_service_class()


# ---------------------------------------------------------------------------
# Session-scoped factories (composition root shared by api and bot)
# ---------------------------------------------------------------------------


def build_briefing_service(
    session: Any,
    *,
    quote_service: Any = None,
    briefing_agent: Any = None,
    full_context: bool = True,
) -> Any:
    """Build a ``BriefingService`` bound to ``session`` — one wiring for every adapter.

    ``quote_service`` / ``briefing_agent`` default to the bootstrapped singletons (the
    api passes its FastAPI dependencies so test overrides keep working).

    ``full_context=True`` adds the P&L, thesis, lessons and investor-profile sources
    (what bot ``/morning_brief`` wires; the api uses it too since Q6). ``False`` is the
    reduced wiring (watchlist + quotes + agent only). The bot cog
    (``bot/commands/briefing.py``) should switch to this factory with the default.
    """
    from src.briefing.service import BriefingService  # noqa: PLC0415
    from src.watchlist.service import WatchlistService  # noqa: PLC0415

    quotes = quote_service if quote_service is not None else get_quote_service()
    agent = briefing_agent if briefing_agent is not None else get_briefing_agent()
    extra: dict[str, Any] = {}
    if full_context:
        from src.ai.memory.investor_profile import InvestorProfileService  # noqa: PLC0415
        from src.ai.memory.lesson_service import LessonService  # noqa: PLC0415
        from src.thesis.service import ThesisService  # noqa: PLC0415

        extra = {
            "pnl_service": get_pnl_service_class()(session=session, quote_service=quotes),
            "thesis_service": ThesisService(session=session),
            # LessonService is stateless (static methods): the class itself is the
            # truthy sentinel BriefingService._build_lessons_context expects.
            "lesson_service": LessonService,
            "investor_profile_service": InvestorProfileService(session=session),
        }
    return BriefingService(
        watchlist_service=WatchlistService(session=session),
        quote_service=quotes,
        briefing_agent=agent,
        session=session,
        **extra,
    )


def get_thesis_lookup() -> Any:
    """Thesis adapter behind ``portfolio.ports.ThesisLookup``.

    Stateless, so it is built on first use: portfolio services work without
    ``bootstrap()`` having run (scripts, tests), as they did before the port.
    """
    if container.thesis_lookup is None:
        from src.thesis.portfolio_lookup import PortfolioThesisLookup

        container.thesis_lookup = PortfolioThesisLookup()
    return container.thesis_lookup


def get_signal_lookup() -> Any:
    """Watchlist adapter behind ``portfolio.ports.SignalLookup`` (built on first use)."""
    if container.signal_lookup is None:
        from src.watchlist.portfolio_signal_lookup import PortfolioSignalLookup

        container.signal_lookup = PortfolioSignalLookup()
    return container.signal_lookup


def get_session_factory() -> Any:
    if container.session_factory is None:
        raise RuntimeError("bootstrap() has not been called")
    return container.session_factory


def get_recent_reviews_store() -> Any:
    if container.recent_reviews_store is None:
        raise RuntimeError("bootstrap() has not been called")
    return container.recent_reviews_store


def get_portfolio_query_adapter() -> Any:
    if container.portfolio_query_adapter is None:
        raise RuntimeError("bootstrap() has not been called")
    return container.portfolio_query_adapter


def get_investor_profile_service() -> tuple[Any, ...] | None:
    """Return (InvestorProfileService class, user_id str) or None if not initialised.

    Returns None (not raises) when scheduler_user_id is not configured —
    callers must handle the None case gracefully.
    """
    return container.investor_profile_service


def get_ai_context_sources() -> Any:
    """Return the wired ``DomainContextSources``.

    Before ``bootstrap()`` (unit tests, scripts) a fresh default wiring is returned
    instead of raising — providers are stateless, so nothing is cached here and
    ``bootstrap()`` stays the only writer of the container.
    """
    if container.ai_context_sources is not None:
        return container.ai_context_sources
    return _build_ai_context_sources()


def get_memory_consolidator() -> Any:
    """Return the MemoryConsolidator singleton or None if not initialised.

    Returns None (not raises) when scheduler_user_id is not configured —
    callers must handle the None case gracefully.
    """
    return container.memory_consolidator


def get_briefing_listener() -> Any:
    """Return the BriefingListener singleton or None if not initialised.

    Returns None (not raises) when scheduler_user_id is not configured —
    callers must handle the None case gracefully.
    """
    return container.briefing_listener


# ---------------------------------------------------------------------------
# Test hook — reset toan bo singleton ve None (chi dung trong tests)
# ---------------------------------------------------------------------------


def reset_singletons() -> None:
    """Reset all bootstrap singletons to ``None`` so ``bootstrap()`` re-wires from scratch.

    Tests only. Also resets the global EventBus so listeners registered by a
    previous ``bootstrap()`` do not leak across tests.
    """
    container.reset()
    from src.platform.event_bus import reset_event_bus

    reset_event_bus()
