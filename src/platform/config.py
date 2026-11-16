"""Platform configuration.

Owner: platform segment.
Single source of truth for all settings. All segments import from here.
"""

from __future__ import annotations

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Runtime
    environment: str = "development"  # development | test | production

    # Database
    database_url: str = "sqlite+aiosqlite:///./stock_agent.db"
    # Set DB_ECHO=true in .env to enable SQL query tracing.
    # Intentionally separate from is_development — avoids log noise in dev by default.
    db_echo: bool = False

    # Discord bot
    discord_token: SecretStr = SecretStr("")
    discord_guild_id: str = ""  # Set để sync slash commands tức thì (guild-specific)
    # Bỏ trống = global sync (~1 giờ)

    # AI guardrails (shared AIClient). 0 = unlimited. Counted per ICT day, per process.
    ai_daily_budget_calls: int = 0
    ai_daily_budget_tokens: int = 0
    # Circuit breaker: after N consecutive upstream failures, fail fast for cooldown seconds.
    ai_circuit_failures: int = 5
    ai_circuit_cooldown_s: float = 60.0

    # Owner User ID
    owner_user_id: str = ""

    # Dashboard API access (single-user). Browser logs in once with this key and
    # receives an HttpOnly cookie; scripts send it as the X-API-Key header.
    # Empty = only loopback clients (127.0.0.1/::1) and ENVIRONMENT=test are allowed.
    dashboard_api_key: SecretStr = SecretStr("")
    # Cloudflare Access (src/api/cf_access.py). With both set, a valid Access JWT signs the
    # owner in (e.g. Google login at Cloudflare) and DASHBOARD_API_KEY becomes optional.
    # Team domain like "myteam.cloudflareaccess.com"; AUD = the Access application's
    # "Application Audience (AUD) Tag". Allowed emails: comma-separated; empty = anyone the
    # Access policy lets through.
    cf_access_team_domain: str = ""
    cf_access_aud: str = ""
    cf_access_allowed_emails_raw: str = ""
    # Bind address for `python -m src.api` (container entrypoint passes its own --host).
    api_host: str = "127.0.0.1"

    # Perplexity AI
    perplexity_api_key: SecretStr = SecretStr("")

    # CORS (comma-separated origins). The API sends credentials (session cookie), so a
    # wildcard origin is rejected at startup: list exact origins instead.
    cors_origins_raw: str = "http://localhost:3000,http://localhost:8080"

    # Feature flags
    mock_market: bool = False  # Force MockAdapter regardless of environment

    # Trading hours guard (Asia/Ho_Chi_Minh = UTC+7)
    # Ngoài giờ này + T7/CN → QuoteService trả cached quote (hoặc skip fetch)
    # Set MARKET_FETCH_ALWAYS=true trong .env để disable guard (debug/backfill)
    market_open_hour: int = 9  # 09:00 ICT
    market_open_minute: int = 0
    market_close_hour: int = 15  # 15:00 ICT (sau ATC ~14:45)
    market_close_minute: int = 15
    market_fetch_always: bool = False  # bypass guard khi cần debug
    # S-21 (docs/architecture/adr-0001-shared-quote-store.md): > 0 → QuoteService reuses
    # quotes any process saved to market_quote_cache within N seconds before calling the
    # broker, so API + bot do not double the calls. 0 = off (per-process fetch as before).
    quote_shared_max_age_secs: float = 0.0

    # Briefing scheduler
    morning_channel_id: str = ""
    eod_channel_id: str = ""
    scheduler_user_id: str = ""

    # Alert channel — cảnh báo quan trọng (vd ProactiveWatchSubscriber, đèn kế hoạch đổi màu).
    # Bỏ trống = alert subscribers bị disable (không fallback sang morning_channel).
    discord_alert_channel_id: str = ""

    # Decision review channel — PostMortemSubscriber (post-mortem / decision replay).
    # Bỏ trống = fallback sang morning_channel_id.
    discord_decision_channel_id: str = ""

    # Alert auto-reactivation cooldown
    # Alerts with auto_reactivate=True will be reset to ACTIVE after this many hours
    # following their triggered_at timestamp. Set to 0 to disable.
    alert_reactivate_cooldown_hours: int = 4

    # ------------------------------------------------------------------
    # Trading costs (VN market) — Wave 1
    # Applied to PnL so realized/unrealized numbers reflect what actually
    # lands in the investor's account. AI agents learn from these numbers
    # via outcome evaluation — gross-of-fee data systematically teaches
    # the system an overly optimistic version of the past.
    # Override in .env to match your broker (e.g. TRADE_FEE_PCT=0.0015).
    # ------------------------------------------------------------------

    trade_fee_pct: float = 0.0025  # 0.25% brokerage fee per side (buy AND sell)
    sell_tax_pct: float = 0.001  # 0.1% personal income tax on SELL proceeds

    # ------------------------------------------------------------------
    # Position sizing (Wave 2) — fixed-fractional risk model.
    # max_qty = (equity × risk_per_trade_pct) / (entry − stop), capped by
    # max_position_pct of equity and available cash.
    # ------------------------------------------------------------------

    risk_per_trade_pct: float = 0.01  # risk 1% NAV per trade (fixed-fractional)
    max_position_pct: float = 0.20  # one position ≤ 20% NAV (khớp risk_appetite text)
    default_stop_loss_pct: float = 0.07  # fallback stop khi thesis không có stop_loss
    portfolio_cash_vnd: float = 0.0  # tiền mặt hiện có; 0 = ước tính từ realized PnL

    # Wave 8.4 — sector concentration warning (advisory, KHÔNG hạn chế qty).
    # Khớp đúng ngưỡng đang dùng ở briefing/service.py::_CONCENTRATION_THRESHOLD
    # để hai điểm trong loop (briefing passive + pretrade active) thống nhất 1 số.
    # Không hard-block vì investor_preferred_sectors cho thấy tập trung ngành
    # có thể là chiến lược chủ đích, không phải lỗi.
    sector_concentration_warn_pct: float = 0.50

    # Alert digest (Wave 4b) — cap signals per scan notification to avoid
    # Discord noise when the whole watchlist moves at once (open/close bursts).
    scan_alert_digest_top_n: int = 5  # top-N signals shown; rest collapsed to a summary line

    # ------------------------------------------------------------------
    # Investor Static Profile — Wave 1 Blueprint V2
    # Edit these in .env when your investment style changes.
    # Consumed by InvestorProfileService.StaticProfile.from_settings()
    # and injected into every AI agent call via ContextBuilder (Wave 2).
    # ------------------------------------------------------------------

    investor_risk_appetite: str = "medium — max drawdown 15%, position size ≤20%, không dùng margin"
    investor_thesis_style: str = (
        "fundamental + macro top-down, hold 2-6 tháng, tập trung chu kỳ ngành"
    )
    investor_trading_horizon: str = "positional — không day trade, không T+"
    investor_preferred_sectors: str = (
        "tài chính (VCB, BID, CTG, TCB, MBB), "
        "nguyên vật liệu và sắt thép (HPG, HSG, NKG, TLH), "
        "năng lượng (PVD, BSR, GAS, PLC)"
    )
    investor_avoid: str = (
        "cổ phiếu penny dưới 5000đ, "
        "nhóm bất động sản thanh khoản thấp, "
        "IPO năm đầu, "
        "T+ dưới 10 ngàn đơn vị/phiên"
    )

    @field_validator("cors_origins_raw")
    @classmethod
    def _reject_wildcard_origin(cls, v: str) -> str:
        origins = [o.strip() for o in v.split(",") if o.strip()]
        if any("*" in o for o in origins):
            raise ValueError(
                "CORS_ORIGINS_RAW must list exact origins; '*' is not allowed because "
                "the API sends credentials (cookies)."
            )
        return v

    @field_validator("cf_access_team_domain")
    @classmethod
    def _bare_team_domain(cls, v: str) -> str:
        v = v.strip().lower().removeprefix("https://").removeprefix("http://").rstrip("/")
        if v and ("/" in v or not v.endswith(".cloudflareaccess.com")):
            raise ValueError("CF_ACCESS_TEAM_DOMAIN must look like 'myteam.cloudflareaccess.com'.")
        return v

    # ------------------------------------------------------------------
    # Derived properties
    # ------------------------------------------------------------------

    @property
    def cf_access_enabled(self) -> bool:
        return bool(self.cf_access_team_domain and self.cf_access_aud.strip())

    @property
    def cf_access_allowed_emails(self) -> frozenset[str]:
        raw = self.cf_access_allowed_emails_raw
        return frozenset(e.strip().lower() for e in raw.split(",") if e.strip())

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def is_development(self) -> bool:
        return self.environment == "development"

    @property
    def is_test(self) -> bool:
        return self.environment == "test"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins_raw.split(",") if o.strip()]

    @property
    def briefing_scheduler_enabled(self) -> bool:
        """True only when all three scheduler fields are configured."""
        return bool(self.morning_channel_id or self.eod_channel_id) and bool(self.scheduler_user_id)

    @property
    def alert_channel_id(self) -> str:
        """Alert channel cho cảnh báo quan trọng (InvalidationSubscriber,
        PositionRiskSubscriber, ProactiveWatchSubscriber, scan watchlist, đèn kế hoạch).

        KHÔNG fallback sang morning_channel_id — nếu DISCORD_ALERT_CHANNEL_ID chưa set,
        các subscriber này sẽ bị disable để tránh trộn alert vào briefing channel.
        """
        return self.discord_alert_channel_id

    @property
    def decision_channel_id(self) -> str:
        """Decision review channel cho PostMortemSubscriber (post-mortem / decision replay).

        Fallback sang morning_channel_id vì post-mortem review thuộc nội dung briefing.
        """
        return self.discord_decision_channel_id or self.morning_channel_id

    @property
    def is_single_user(self) -> bool:
        """True khi app chạy single-owner mode (no multi-user auth)."""
        return bool(self.owner_user_id)


# Singleton — imported directly by most modules
settings = Settings()


def get_settings() -> Settings:
    """Factory returning the singleton Settings instance.

    Useful for FastAPI Depends() and testing overrides:
        app.dependency_overrides[get_settings] = lambda: test_settings
    """
    return settings
