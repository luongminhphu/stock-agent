# api

Owner: HTTP API surface and the `/app` web UI.

**Boundary:** FastAPI app, route definitions, DTOs/response models, OpenAPI schema, auth
(`auth.py`), security headers (`security_headers.py`), the static UI in `static/app/`.

**Contract:** Routes expose capabilities from `readmodel` and domain services only. No business
logic in route handlers — validate input, call a service or readmodel query, return a DTO.
`api` imports no `*.models` (`adapters-no-orm`) and no `*.repository`
(`adapters-no-repository`); simple reads go through `readmodel/lookups.py`.

**Do NOT put here:** domain logic, AI prompts, direct DB queries outside readmodel.

## Rules

- **Auth:** every router except `/health` and `/api/auth` is included with
  `dependencies=[Depends(require_api_access)]`: HttpOnly cookie from `POST /api/auth/login`, or the
  `X-API-Key` header (`DASHBOARD_API_KEY`), or a verified Cloudflare Access JWT (`cf_access.py`,
  enabled by `CF_ACCESS_TEAM_DOMAIN` + `CF_ACCESS_AUD`; RS256 against the team certs, AUD, issuer,
  expiry, optional email allowlist). With no key and no Access config only loopback clients pass;
  with Access configured loopback is not trusted.
  `{user_id}` in a URL must equal `OWNER_USER_ID`.
- **Errors:** 5xx details go through `errors.hide_exc(exc, "<thông điệp tiếng Việt>")`, which logs
  the exception with a trace id and returns a safe message. Never return `str(exc)`.
- **v1 DTOs:** request bodies inherit `dto/common.V1RequestModel` (`extra="forbid"`) and use the
  `Ticker` / `DerivCode` field types and the caps (`MAX_QTY`, `MAX_STOCK_PRICE`, `FREE_TEXT_MAX`);
  path and query tickers use `TickerPath` / `TickerQuery` (SEC-08/09/10). Some route modules
  still define their DTO classes inline (`portfolio.py`, `derivatives.py`, `plans.py`,
  `decisions.py`, `pretrade.py`; audit A-28).
- **GET never has side effects:** scans and brief generation are `POST` (A-01, A-25).
- **CORS:** exact origins from `CORS_ORIGINS_RAW` (a `*` is rejected at startup), methods
  GET/POST/PUT/PATCH/DELETE, headers `Content-Type`, `X-API-Key`, `X-Request-ID`.
- **CSP:** the only inline script is the theme bootstrap, allowed by a hash computed at startup.
- `/docs` and `/openapi.json` are off when `ENVIRONMENT=production`.

## UI routes

- `/app` serves `static/app/index.html` (no-store); unauthenticated → 303 to `/app/login`.
- `/dashboard` and `/dashboard/login` are 308 redirects to `/app` and `/app/login`; the legacy
  dashboard was removed in #112.
- See the `stock-ui` project skill (`.claude/skills/stock-ui/SKILL.md`) for how to change a
  screen.

## /api/v2 (new UI at `/app`)

Envelope `{data, meta}` and error contract live in `dto/v2/__init__.py`; DTOs in `dto/v2/*.py`
(`extra="forbid"`). Routers are mounted under `/api/v2` with `require_api_access`.

| Route | Module | Readmodel |
|---|---|---|
| `GET /shell/market-strip` | `routes/v2_shell.py` | `shell_query.market_strip` (provider failure → `meta.partial=["quotes"]`) |
| `GET /symbols?q=&limit=` | `routes/v2_shell.py` | `shell_query.search_for_user` |
| `GET /screens/today?phase=` | `routes/v2_screens.py` | `today_screen.TodayScreenQuery` (brief/attention/plans/decisions; phase from ICT time) |
| `GET /screens/market` | `routes/v2_screens.py` | `market_screen.MarketScreenQuery` (indices, mood, sector heatmap, catalysts; RRG lazy via `/api/v1/rrg/thesis`) |
| `GET /screens/derivatives` | `routes/v2_screens.py` | `derivatives_screen.DerivativesScreenQuery` (contracts, basis, VN30 precedents, book, hedge; `hedge_view` shared with v1 `/derivatives/hedge`) |
| `GET /screens/plans` | `routes/v2_screens.py` | `plans_screen.PlansScreenQuery` (plans, journal + lessons, decision tally, accuracy ledger) |
| `GET /screens/ticker/{ticker}` | `routes/v2_screens.py` | `ticker_screen.TickerScreenQuery` (6 panels; unknown ticker → 404 `TICKER_NOT_FOUND`) |
| `GET /screens/board` | `routes/v2_screens.py` | `board_screen.BoardScreenQuery` (panels `board` + `plans`, one session each; `partial`: plans, quotes) |

Writes from `/app` (buy/sell, plans, derivatives positions, simulator, watchlist) use the
`/api/v1/*` routes.

## /api/v1 adapters moved out of routes

| Route | Now calls |
|---|---|
| `POST /portfolio/{buy,sell,adjust}`, `PUT /portfolio/positions/{ticker}` | `TradeUseCase` / `PortfolioService`; the snapshot refresh is the portfolio hook `refresh_snapshot_after_commit` |
| `GET /portfolio/trades` | `readmodel.portfolio_history_query.PortfolioHistoryQuery.timeline` |
| `GET /readmodel/dashboard/portfolio/trades` | `readmodel.portfolio_query_service.PortfolioTradesQuery` |
| `GET /derivatives/positions` | `DerivativePositionService.book_view` |
| `GET /derivatives/hedge` | `readmodel.derivatives_screen.hedge_view` |
| `/plans/*` suggest, check, explain | `thesis.plan_service` (`PlanCheckService`, `validate_plan_levels`, `explain_plan` → `ai.PlanExplainer`) |
| `/thesis/suggest`, `GET /thesis/{id}` score | `thesis.SuggestService`, `ThesisService.get_with_health` |
| `/memory/snapshot` | `ai.memory.MemoryService` |
| `/briefing/*` | `platform.bootstrap.build_briefing_service` (full context: P&L, thesis, lessons, investor profile) |

Still in routes: RRG ticker merge/trail/cache (`routes/rrg.py`), the sizing route's live-quote
fallback (`routes/portfolio.py`, A-29), private `_today_ict` imports (A-27).
