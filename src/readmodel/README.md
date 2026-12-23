# readmodel

Owner: read-optimized projections for UI and queries.

**Boundary:** dashboard service, leaderboard service, thesis timeline read queries, optimized read queries and projections for API/bot consumption.

**Contract:** All queries here are read-only. No writes. No business logic. The package exports
`DashboardService`, `StatsService`, `ThesisQueryService`, `PortfolioQueryService`,
`BacktestingService`, `ThesisTimelineService`, `TodayLoopQueryService`, `RecentReviewsStore`,
`DashboardTTLCache`, `CacheSubscriber`, `get_readmodel_cache`; screen queries are imported from
their modules. Write-side mutations must go through domain segment services.

**Do NOT put here:** write-side business logic, AI calls, broker adapters, service lookup.

## Rules

- Contract `readmodel-read-only` (blocking): no import of `ai.agents`, `ai.client`,
  `market.adapters` or `platform.bootstrap`. Prices and ticker context come from services the
  caller **injects** (`quote_service`, `baserate_service`, `session_factory`…), e.g.
  `BoardScreenQuery(session_factory, quote_service, baserate_service)`; the api route or bot
  resolves them.
- One session per request (D-22); a quote fetch never runs inside an open transaction.
- Each optional source runs inside `session.begin_nested()` (SAVEPOINT, D-21): a failing query
  on PostgreSQL only loses its own panel, reported as `meta.partial`, never as exception text.
  Postgres test: `tests/readmodel/test_savepoint_sources.py` (CI job "Characterization
  (Postgres 16)").
- Prices: `Quote.settled_price` everywhere (Q5 / D-19).
- Day buckets use the Asia/Ho_Chi_Minh date (`AccuracyProjection._trend`, D-18);
  `BacktestingService.get_verdict_accuracy` aggregates in SQL.

## Queries for adapters

- `lookups.py`: small reads for api/bot that must not import repositories
  (`open_positions`, `thesis_tickers`).
- `portfolio_history_query.PortfolioHistoryQuery.timeline(user_id, ticker, limit)`: trade
  timeline for `GET /api/v1/portfolio/trades`.
- `portfolio_query_service.PortfolioTradesQuery.get(user_id, quote_service)`: trades payload for
  `GET /api/v1/readmodel/dashboard/portfolio/trades`.
- `universe_query`: the user's known tickers (portfolio ∪ watchlist ∪ thesis) for the symbol
  registry, and `eod_capture_tickers` for the EOD close capture job.
- `derivatives_screen.hedge_view`: hedge plan, shared by `/screens/derivatives` and
  `/api/v1/derivatives/hedge`.
- Known gap: `timeline_service` thesis timelines take only `thesis_id`, no `user_id` scope
  (audit D-32 / A-17).

**Screen cache (`screen_cache.py`):** the six `/api/v2/screens/*` routes keep a full result
30–60 s per user (+ ticker / day / phase); results with `partial` panels are never cached.
`api/screen_cache_middleware.py` evicts every screen after any successful write to `/api/`.
Per process (S-16): bot writes do not evict it; the TTL bounds how long numbers can lag.

**Screen queries for `/app` (/api/v2):** `shell_query` — market strip (index quotes, ratios
not percents) and ticker search (accent-insensitive, the user's known tickers first).
`board_screen` — "Danh mục": position board + natural frequency (wins/episodes) + stored plan
lights; ratios as fractions; row errors as flags (never exception text).
`ticker_screen` — "Chi tiết mã": quote, precedents (natural frequency per horizon, episode
returns, path to Stop/Target), 120 closes, stored plan, position, last 10 decisions.
The plan carries its stored invalidation rules (`invalidation_rules`); with an injected
`stats_service` they are evaluated for today (`plan.invalidation`, via
`thesis.invalidation_rules.InvalidationRuleService`; failure → partial `invalidation`).
`stories_query` — precedent stories (`stats.stories.build_stories`) for `board_screen` and
`ticker_screen` when `stats_service` is injected (`BoardScreenQuery(..., stats_service)`):
evidence only from `BaseRateReport.analogs` at the 60-session horizon (`precedents_from`); the
user's BUY days in ICT (`buy_dates`) feed `StoryLoader.user_chases` once per request; `Unavailable`
statistics become `None`. Each board row and the ticker screen carry `stories` (failure → `[]` and
partial `stories`); the ticker screen also carries `watched` (failure → False, partial `watched`).
`today_screen` — "Hôm nay": stored brief (no AI call), attention items, plan lights, today's
decisions; phase morning/session/eod from ICT time. Briefs since PR 2F expose `extremes`
(stored lines read back into metric/value/side/n/period by `extreme_out`) and no `sentiment`.
`market_screen` — "Thị trường": indices, last scan mood, today's change of followed tickers by
sector, pending catalysts; with injected `baserate_service` + `stats_service`, VN-Index
`stories` (failure → `[]` and partial `stories`).
`derivatives_screen` — "Phái sinh": VN30F contracts, basis vs history, VN30 precedents, futures
book with marks, hedge plan (`hedge_view`, also used by `/api/v1/derivatives/hedge`); with an
injected `stats_service`, VN30 `stories` from the `vn30` report and `basis` already fetched (no
stories when `vn30` failed; failure → `[]` and partial `stories`).
`plans_screen` — "Kế hoạch": open plans (stored check), decision journal + lessons, natural
frequency of evaluated decisions, AccuracyProjection summary.
With an injected `stats_service` (`PlansScreenQuery(session_factory, stats_service)`) it adds
`decision_stats` (`decision_stats.DecisionStatsQuery`): the owner's real closed trades, FIFO-paired
by `portfolio.round_trips`, through `StatsService.decisions` — summary ≤ 2 sentences (plain
language checked), detail lines, warnings, n, period, win rate as "x/n lệnh có lãi", expectancy,
losers vs winners holding days, same cash flows in VN-Index and E1VFVN30. Absent when not injected.

## Cache invalidation (D-28)

- `DashboardTTLCache` is per process. The API assumes a single worker; with more workers,
  invalidation does not propagate and staleness is bounded only by the TTL.
- Write paths evict with `cache_subscriber.invalidate_after_commit(session, user_id, ...)`:
  the eviction runs only after the session commits (dropped on rollback), so a concurrent
  read can no longer re-cache pre-commit rows.
- `CacheSubscriber` also evicts `thesis_detail`, `stats`, `attention`, `recent_signals` on
  `UserActionEvent` (trades) and `ThesisClosedEvent`, both published after commit.
