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
| `GET /screens/plans` | `routes/v2_screens.py` | `plans_screen.PlansScreenQuery` (plans + stored invalidation rules, journal + lessons, decision tally, accuracy ledger, `decision_stats` via `deps.get_optional_stats_service`) |
| `GET /screens/ticker/{ticker}` | `routes/v2_screens.py` | `ticker_screen.TickerScreenQuery` (6 panels; unknown ticker → 404 `TICKER_NOT_FOUND`) |
| `PUT/DELETE /theses/{id}/invalidation-rules` | `routes/v2_theses.py` | `ThesisService.set_invalidation_rules` / `clear_invalidation_rules` (422 `INVALID_RULE`, 404 `THESIS_NOT_FOUND`, 409 `THESIS_CLOSED`) |
| `GET /screens/board` | `routes/v2_screens.py` | `board_screen.BoardScreenQuery` (panels `board` + `plans`, one session each; `partial`: plans, quotes) |

### /api/v2/glossary and /settings/level (`routes/v2_glossary.py`)

Thin adapter over `glossary.service.GlossaryService` (DTOs in `dto/v2/glossary.py`). Terms carry
`{key, term, aliases, definition (1 sentence), example, why, level, source, ai_explained,
label}`; approved AI suggestions have `ai_explained=true`, `label="AI giải thích"`.

| Route | Service method |
|---|---|
| `GET /glossary?level=&q=` | `list_terms` (level filter, `q` = search) |
| `GET /glossary/{key}` | `get` (key, term or alias, case/diacritics-insensitive; 404 `TERM_NOT_FOUND`) |
| `POST /glossary/find {text}` | `index().find` → `{matches[{key,start,end,text}], terms[]}` |
| `GET /glossary/suggestions?status=pending\|approved\|rejected\|all&limit=` | `list_suggestions` |
| `POST /glossary/suggestions/{id}/approve`, `/reject` | `approve`, `reject` (404 `SUGGESTION_NOT_FOUND`, 409 `SUGGESTION_NOT_PENDING` / `TERM_DUPLICATE`) |
| `GET /settings/level`, `PUT /settings/level {level}` | `get_level` (default `co_ban`), `set_level` |
| `POST /glossary/suggestions {term}` | `ai.agents.glossary_suggest.GlossarySuggestAgent.suggest` → `add_pending` (201, always `pending`, label "AI giải thích"; 409 `TERM_DUPLICATE` before any AI call for a known term; 422 `SUGGESTION_INVALID`; 503 `AI_UNAVAILABLE` when AI is off, fails or the draft fails the validator twice) |

### /api/v2/explain ("Con số này nghĩa là gì?", `routes/v2_explain.py`)

`POST /explain {kind (≤ 40, [A-Za-z0-9_-]), numbers (object, compact JSON ≤ 8 KB → else 422),
level?}` → `{data: {text: str|null, source: "ai"|"none", label: "AI diễn giải số liệu"}}`.
Calls `ai.agents.explain_numbers.ExplainNumbersAgent` (1–2 sentences, `stats.language`, cached
by kind + level + numbers). `level` defaults to the saved explain level. AI off, over budget,
failing or a rejected answer → 200 with `text: null`. Body over 9 KB (Content-Length) → 413.

### /api/v2/stats (precedent statistics, `routes/v2_stats.py`)

Read-only; every route calls one `market.stats_service.StatsService` method
(`deps.get_stats_service`) and maps the `src.stats` result with `dto/v2/stats.py`. Body inside
the envelope: `{summary (≤ 2 sentences, checked by stats.language), detail[], data{typed
numbers, fractions}, warnings[], unavailable[{field, reason}]}`; a fully unavailable analysis
is 200 with `data: null`. Tickers are upper-cased and checked against the registry (market
indexes allowed; unknown → 404 `TICKER_NOT_FOUND`), ≤ 50 tickers, ≤ 200 trades; 5xx via
`hide_exc` (`STATS_FAILED`).

| Route | Service method |
|---|---|
| `GET /stats/{ticker}/baserate?condition=<json>&horizons=5,20,60,250` | `baserate` (no condition → preset `price_vs_ma` 200 above, `data.default_condition=true`; bad JSON/condition → 422 `INVALID_CONDITION`) |
| `GET /stats/{ticker}/drawdown`, `/valuation`, `/volregime`, `/seasonality` | `drawdown`, `valuation`, `vol_regime`, `seasonality` |
| `GET /stats/{ticker}/liquidity?position_value=` | `liquidity` |
| `GET /stats/{ticker}/event?kind=earnings\|ex_date` | `event_study` |
| `GET /stats/breadth?tickers=` | `breadth` (default VN30 list) |
| `GET /stats/extremes?tickers=` | `extremes` (VN-Index always included) |
| `POST /stats/portfolio` `{holdings: {ticker: value}}` | `portfolio` |
| `POST /stats/decisions` `{trades: [...]}` | `decisions` (from the owner's own trades: PR 2G) |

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
