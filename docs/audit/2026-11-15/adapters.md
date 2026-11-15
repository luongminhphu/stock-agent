# Adapter thinness and module boundary audit for stock-agent

Scope: `src/api/routes/*.py`, `src/api/deps.py`, `src/bot/commands/*.py`, and every `src/bot/*.py` except `scheduler.py`. `scheduler.py` is covered only in the large-file section (§5). Segment-boundary checks cover all of `src/`.

Rules checked:
- README "Ownership rules": bot and api are thin adapters; thesis rules live in thesis; watchlist rules live in watchlist and stay out of the AI agent; read/query concerns go to readmodel; prompt and schema concerns stay in ai.
- Each `src/*/README.md`, in particular:
  - api: "no direct DB queries outside readmodel".
  - readmodel: "no writes, no AI calls, no market data fetching".
  - thesis: "no AI client calls".
  - portfolio: "Does NOT import from ai, thesis, watchlist, briefing…".
  - watchlist: "imports no thesis business logic".

Method: I read each file listed in the table below; nothing in the table comes from speculation. No repository file was modified. The scratch files (`deps.py`, `proposed.ini`, `internals.json`) are in the scratchpad.

---

## 1. Current `lint-imports` result

```
$ PYTHONPATH=. lint-imports --no-cache
Analyzed 220 files, 858 dependencies.
platform không import business segment (trừ bootstrap/wiring) KEPT (37 ignored imports)
bot và api là adapter mỏng — không import ORM models KEPT
domain segment không import bot/api KEPT
market là upstream — không import readmodel/thesis/portfolio/briefing/watchlist KEPT
Contracts: 4 kept, 0 broken.
```

All 4 contracts pass. They are too narrow, though: they forbid `*.models` only, and nothing covers repositories, portfolio's README rule, or readmodel and thesis purity.

To test this, I ran 4 **proposed** contracts from `scratchpad/proposed.ini` (they are not committed). All 4 break:

```
PROPOSED api/bot khong import repository BROKEN
  src.api.routes.memory -> src.ai.memory.repository (l.48, l.85)
  src.bot.commands.memory -> src.ai.memory.repository (l.54)
  src.api.routes.derivatives -> src.portfolio.repository (l.146)
  src.api.routes.readmodel -> src.portfolio.repository (l.34)
  src.bot.commands.portfolio -> src.portfolio.repository (l.323)
PROPOSED portfolio khong import thesis/watchlist/ai/briefing BROKEN
  src.portfolio.pnl_service -> src.thesis.models (l.346)
  src.portfolio.position_sizing_service -> src.thesis.repository (l.458)
  src.portfolio.service -> src.thesis.models (l.200)
  src.portfolio.trade_usecase -> src.thesis.decision_service (l.542)
  src.portfolio.trade_usecase -> src.thesis.repository (l.398)
  src.portfolio.position_sizing_service -> src.watchlist.repository (l.352)
  src.portfolio.position_sizing_service -> src.watchlist.signal_engine (l.353)
PROPOSED readmodel khong fetch market / service locator BROKEN
  src.readmodel.enrichment -> src.platform.bootstrap (l.26)
  src.readmodel.today_loop_digest -> src.platform.bootstrap (l.25)
PROPOSED thesis khong goi AI client truc tiep BROKEN
  src.thesis.post_mortem_service -> src.ai.client (l.25)
```

**Linter blind spot:** `src/thesis/__init__.py:28` and `src/watchlist/__init__.py:28` re-export `ThesisRepository` and `WatchlistRepository`. Because of that, the following imports pass even the proposed repository contract:

- `api/routes/rrg.py:33`
- `bot/commands/thesis_crud.py:25`
- `bot/commands/conviction_timeline.py:77`
- `bot/commands/portfolio.py:348`

---

## 2. Findings

| ID | segment | file:line | severity | skill | finding | recommendation | risk of change | effort |
|---|---|---|---|---|---|---|---|---|
| A-01 | api→watchlist | api/routes/readmodel.py:71-95, 230-233 | high | idempotency-and-side-effects | `GET /readmodel/dashboard/scan/latest` calls `ScanService.scan_user_if_stale()` in a new session and commits it. A full scan writes `WatchlistScan`, runs `AlertService` (marks alerts triggered) and emits `SignalDetected`/`ScanCompleted` events (watchlist/scan_service.py:12-21, 290, 466-467). A dashboard poll can therefore fire alerts. There is no lock, so 2 concurrent polls can scan twice. | Make the GET read-only: return the latest snapshot plus a `stale` flag. Freshness belongs to the scheduler or `POST /watchlist/scan`. If on-read refresh must stay, move it into `watchlist.ScanService.ensure_fresh()` behind an advisory lock. | Medium: the dashboard can show an older snapshot until the next scheduled scan. | M |
| A-02 | api/bot↔portfolio | portfolio/trade_usecase.py:197-203, 284-290, 339-360; api/routes/portfolio.py:281, 344; bot/commands/base.py:74-81 (commit on exit) | high | idempotency-and-side-effects | `TradeUseCase` publishes `UserActionEvent` with `asyncio.create_task` **before** the adapter commits. The api commits at l.281/344; the bot commits when `db_session()` exits. `core/user_action_listener.py` handles SELL in its own session (l.88-110, 186), so it can close the thesis and deprioritize the watchlist item even when the trade commit fails or rolls back. | Make the commit boundary explicit. Either `TradeUseCase` commits and then publishes, or it returns pending domain events for the adapter to publish after commit (or writes them to an outbox table). | Medium: affects every buy/sell path in api, bot and the feedback loop. | M |
| A-03 | bot | bot/commands/portfolio.py:299-390 (`/link_thesis`) | high | backend-design:audit | A whole use case lives in the cog. It imports `PortfolioRepository` (l.323) and `ThesisRepository` (l.348), and it contains the overwrite guard (l.338), the ownership check (l.358), the ticker-match rule (l.365), the mutation (l.374) and the explicit commit (l.376). | Add `PortfolioService.link_thesis(user_id, ticker, thesis_id)` with typed errors (`PositionNotFound`, `AlreadyLinked`, `ThesisNotOwned`, `TickerMismatch`). Check the thesis through a thesis public query, not the repository. | Low: the logic is self-contained. | S |
| A-04 | api | api/routes/portfolio.py:197-235; calls at 289, 359, 442, 510 | high | backend-design:audit | Refreshing today's position snapshot after commit (`EodSnapshotService.refresh_after_trade` in an isolated session) happens only in the api adapter. A grep shows `refresh_after_trade` is called nowhere else, so bot `/buy`, `/sell`, `/position_lock` and `/correct_trade` never refresh. The api and bot therefore behave differently. | Move this into portfolio as an after-commit hook on `TradeUseCase`/`PortfolioService`, or as a portfolio subscriber on a trade event, so both adapters get it. | Low/medium: snapshot timing changes for bot trades. | M |
| A-05 | api | api/routes/portfolio.py:410-418, 545-589 | high | backend-design:audit | The route reaches into the private `svc._repo` (l.412, 546, 547). `/portfolio/trades` merges trades with position-edit audit rows, writes Vietnamese notes, sorts and truncates (l.549-583). `adjust` computes `old_qty` and `bonus_qty` (l.418, 454). Bot `/history` uses `PnlService.get_trade_history`, which has no edit rows, so the two adapters show different histories. | Add `PnlService.get_trade_timeline(user_id, ticker, limit)`, or a readmodel `PortfolioHistoryQuery`, as the single source. `apply_stock_split` should return the before/after quantities. | Low. | S/M |
| A-06 | api | api/routes/readmodel.py:34, 349-380 | high | backend-design:query-discipline | `get_portfolio_trades` assembles the projection in the route: `PortfolioRepository` directly, the `qty > 0` filter rule, `EodSnapshotService` snapshots, `quote_svc.is_market_open()` and `build_price_map`. | Add `readmodel.PortfolioTradesQuery.get(user_id)`. It wraps `build_trades_payload`, and the route keeps a single call. | Low. | M |
| A-07 | api | api/routes/rrg.py:37-38, 69-70, 87-89, 104-133, 160-224 | high | backend-design:audit | The route orchestrates everything: the thesis status scope rule (l.38), the trail-points formula (duplicated at l.70 and l.167), `ThesisRepository` (l.87), the RRG computation, a module-level cache and AI agent construction (l.196). Errors come back as HTTP 200 `{"error": …}` (l.177, 181), and a registry failure is silently ignored (l.191-192). | Add a `market.RRGService.thesis_view(tickers, …)` and a `RotationSignalService` (or put it in readmodel) that own the formula, cache and agent call. Get thesis tickers from `ThesisService.list_active_tickers`. Return 404/502 for errors. | Medium: the frontend depends on the 200 `{error}` shape. | M |
| A-08 | api | api/routes/derivatives.py:136-187 | high | backend-design:audit | `/derivatives/hedge` reads `PortfolioRepository` directly (l.146-148). The route also decides the valuation rule (settled price, else `avg_cost`, l.165) and the index-proxy rule (l.168-169). The contract lookup `next(c for c in …)` at l.167 has no default: a missing series raises `StopIteration`, which becomes a `RuntimeError` and an unhandled 500. | Add `portfolio.HedgeService.plan(user_id, series, ratio)` that calls `market.derivatives.hedge_plan`, and return a typed error when a series is missing. | Low. | M |
| A-09 | api | api/routes/plans.py:190-194 | high | backend-design:data-modeling-discipline | The "stop-loss must be below entry" thesis/plan rule exists only in the route. `thesis.plan_service.create_plan` (l.~200-230) does not validate it, so other callers can bypass it. | Move the check into `create_plan` (or the `NewPlan` value object) and raise a domain error that the route maps to 422. | Low. | S |
| A-10 | api | api/routes/plans.py:231-277 | high | backend-design:audit | `/plans/{id}/explain` builds the AI payload in the route (Vietnamese keys `trang_thai`, `ket_qua`…, l.254-268), which is a prompt concern that belongs in ai. It also evaluates **all** open plans to find one (l.243-245), and it silently drops base-rate errors (l.269-270). | Add `thesis.PlanCheckService.evaluate_one(plan_id, user_id)`. `ai.PlanExplainer` should take typed DTOs and build its prompt context itself. | Low. | M |
| A-11 | api | api/routes/plans.py:110-163, 175-177, 80 | medium | backend-design:audit | `/plans/suggest` decides inside the route: quote fallback when there is no entry price, choice of the 120-session horizon, exchange tick rounding (`snap_to_tick`) and template checks. Other route-level rules: the traffic-light sort priority (l.175) and the `actual_entry_price` or `entry_price` fallback (l.80). | Add `thesis.plan_service.suggest_for_ticker(ticker, entry)` and `list_open_sorted()`. | Low. | S |
| A-12 | api+bot→ai | api/routes/memory.py:47-63, 83-114, 120-306; bot/commands/memory.py:47-110 | medium | backend-design:audit | Both adapters import `MemorySnapshotRepository`. The api decodes the stored JSON blob, maps verdicts to actions (l.185-200), regex-parses `ai_verdict`/`ai_risk_signals` (l.239-306) and converts to ICT. The bot duplicates the load-and-parse (l.96-102). Both silently `except: pass` (api l.148, bot l.101). | Add `ai.memory.MemoryService.get_snapshot_view(user_id)` that returns a typed DTO. Normalize verdict and risk signals when they are written. | Low. | M |
| A-13 | bot→thesis | bot/commands/conviction_timeline.py:77-88; thesis/repository.py:153-160 | high | backend-design:security-discipline | `ThesisRepository.latest_active_by_ticker(ticker)` has no `user_id` filter, and the bot has no owner gate (grep finds no `interaction_check`). Any Discord user can therefore see another user's latest active thesis conviction timeline for a ticker. | Add a `user_id` argument and call it through a thesis/readmodel service, not the repository. | Low. | S |
| A-14 | api | api/routes/decisions.py:216-232, 259-260 | medium | backend-design:auth-and-authorization | `evaluate_decision` takes `user_id` but calls `svc.evaluate_outcome(decision_id)` without it, so there is no ownership check. The api is single-owner today, which limits the impact. `replay_decision` lists 200 decisions again just to find `outcome_pnl_pct`. | Add `evaluate_outcome(decision_id, user_id)` and put `outcome_pnl_pct` on `DecisionReplayEnvelope`. | Low. | S |
| A-15 | api | api/routes/thesis.py:141-153 | medium | backend-design:audit | `/thesis/suggest` resolves `SymbolRegistry` and builds the prompt context string ("Key metrics cần theo dõi…") in the route. | Move this into `ThesisSuggestAgent.suggest(ticker)` with an injected registry, or into `thesis.SuggestService`. | Low. | S |
| A-16 | api | api/routes/thesis.py:249-262, 383-394 | medium | backend-design:audit | The route instantiates `ScoringService`, maps the breakdown and applies the precedence rule "persisted `thesis.score` else computed `total`" (l.254). That rule is duplicated by the readmodel's own scoring. | Add `ThesisService.get_with_health(thesis_id, user_id)` that returns score, tier and breakdown. | Low. | S |
| A-17 | api | api/routes/thesis.py:402-418; api/routes/readmodel.py:458-526 | low | backend-design:auth-and-authorization | The thesis timeline, review timeline and conviction endpoints run without a user scope: `ThesisTimelineService.get_conviction_timeline(thesis_id)` has no `user_id`. The conviction endpoint exists twice (`/thesis/{id}/conviction-timeline` with `le=50` and no price; `/readmodel/thesis/{id}/conviction-timeline` with `le=100` and live price injection). | Keep one endpoint and pass `user_id` to the timeline service. | Low: check frontend usage first. | S |
| A-18 | api | thesis.py:708-712; portfolio.py:284-287, 353-356, 435-439, 502-506; decisions.py:182, 228, 252; briefing.py:100, 119, 135; memory.py:90-94; pretrade.py:81-86; plans.py:124, 130, 273; market.py:89, 137, 209, 254, 288; derivatives.py:122, 131, 159 | medium | backend-design:error-handling-as-design | Catch-all `except Exception` blocks become HTTP 500/502/503 with `detail=str(exc)`. This leaks internals (SQL and driver messages) and turns programming bugs into "service unavailable". | Add a global exception handler with a domain error to HTTP mapping. Unknown errors return a generic 500 with a request id and are logged with the stack trace. | Low. | M |
| A-19 | bot | bot/commands/portfolio.py:121-123, 206-208, 378-380, 463-465, 562-564; thesis_crud.py:79-85, 137-140, 206-209, 291-297; watchlist.py:128, 164, 191, 254, 353; briefing.py:100-108 | medium | backend-design:error-handling-as-design | `send_error(..., str(exc))` shows raw exceptions to Discord users. `position_unlock` (l.508-513) has no generic handler, so a DB error goes unhandled. The `BriefFeedbackView._record` handler (briefing.py:100-108) logs the failure and still replies "Ghi nhận" (recorded). | Add a `BaseCog` error decorator or `cog_app_command_error` handler. Confirm feedback only on success. | Low. | S |
| A-20 | bot→portfolio | bot/commands/portfolio.py:436-442 | medium | backend-design:data-modeling-discipline | The "unlock date must be in the future" rule exists only in the bot. `PortfolioService.edit_position` (portfolio/service.py:467-606) does not check it, so `PUT /portfolio/positions/{ticker}` accepts a past `locked_until`. | Move the rule into `PortfolioService.edit_position`. | Low. | S |
| A-21 | bot | bot/commands/thesis_crud.py:25, 238-282 | medium | backend-design:audit | `/thesis aggregate` reimplements `readmodel.enrichment.fetch_price_and_position`: `ThesisRepository` tickers, bulk quotes via `bootstrap`, a position map with the `qty > 0` rule, and `asyncio.gather`. | Call `list_thesis_tickers` and `fetch_price_and_position` from readmodel, or add `DashboardService.get_thesis_portfolio_aggregate(user_id, enrich=True)`. | Low. | S |
| A-22 | bot+api | bot/commands/briefing.py:131-160 vs api/deps.py:228-242 | medium | backend-design:audit | The cog acts as a composition root: it wires 8 dependencies, including `LessonService` passed as a class "sentinel". The api wiring passes only watchlist, quote and agent, so a brief generated through the api has no PnL, thesis, lessons or investor-profile context. | Add one `bootstrap.build_briefing_service(session)` factory and use it from both adapters. | Medium: api brief content will change. | S |
| A-23 | bot | bot/signal_reaction_listener.py:134-216, 219-247, 313-363 | high | idempotency-and-side-effects | The listener orchestrates 4 side effects: memory log, alert reaction, DecisionLog execution signal and `IGNORE_ALERT` event. The ticker for "bought"/"sold" is guessed by regex (first ALL-CAPS token of 2-5 letters not on a stop list). `DecisionService.record_execution_signal` does not dedupe on `source_ref` (decision_service.py:116-175), so removing and re-adding a reaction appends another DecisionLog, possibly for the wrong ticker. | Put structured refs (ticker, alert_id) in the embed footer or `custom_id`. Publish one `UserReactionEvent` handled in core. Make the write idempotent on (message_id, user, signal). | Medium. | M |
| A-24 | api | api/routes/thesis.py:99-101 (+11 call sites); api/routes/watchlist.py:106-112 | low | backend-design:audit | Write routes invalidate the readmodel cache themselves, through 2 different APIs (`DashboardService.invalidate_thesis_detail` and `get_cache().invalidate_user` with a silent `except: pass`). The invalidation runs before `get_db` commits. Bot writes never invalidate anything because bot and api are separate processes (docker-compose api/bot), and `trigger_review` and `apply_*recommendation` don't invalidate either. Only the 15 s TTL (readmodel/cache.py:54) limits staleness. | Emit domain events (`ThesisChanged`, `WatchlistChanged`) and invalidate in `readmodel.CacheSubscriber`. | Low. | S |
| A-25 | api | api/routes/briefing.py:111-140 | medium | idempotency-and-side-effects | `GET /briefing/morning` and `GET /briefing/eod` generate an AI brief and persist a snapshot. These are side-effecting, costly GETs, and crawlers or prefetch can trigger them. | Deprecate them in favor of `POST /briefing/{phase}/generate`. | Low: check bot or external callers. | S |
| A-26 | api | api/routes/derivatives.py:219-253 | medium | backend-design:audit | The route builds the mark-price map and computes the book aggregates (`open_unrealized_pnl`, `open_margin`, `realized_pnl`). | Add `DerivativePositionService.book_view(user_id, include_closed, marks)`. | Low. | S |
| A-27 | api | api/routes/plans.py:31; derivatives.py:27; board.py:19 | low | backend-design:audit | 3 routes import the private `src.market.ohlcv_service._today_ict`. `derivatives.py:25` also imports another route module (`api.routes.market.baserate_response`). | Add a public `market.clock.today_ict()`, and move `baserate_response` to `api/dto/market.py`. | Low. | S |
| A-28 | api | api/routes/portfolio.py:58-189, 597-615; derivatives.py:32-90, 206-216, 310-323; plans.py:40-59 | low | backend-design:audit | DTOs are defined inline in route modules even though `api/dto/` exists. This adds about 180 lines to portfolio.py alone. | Move them to `api/dto/portfolio.py`, `derivatives.py` and `plans.py`. | Low. | S |
| A-29 | api | api/routes/portfolio.py:636-648 | low | backend-design:audit | The live-quote fallback when `entry_price` is missing is decided in the route. | Have `PositionSizingService.size_for_entry(entry_price=None)` resolve the price. | Low. | S |
| A-30 | thesis→ai | thesis/post_mortem_service.py:24-25, 95-114 | high | backend-design:audit | Thesis calls `AIClient.chat` directly with its own `_SYSTEM_PROMPT` and `_build_prompt`. This breaks the README rule "prompt concern stays in ai" and thesis/README "no AI client calls". | Add `ai.agents.PostMortemAgent.analyze(ctx)`. Thesis only passes the context. | Low. | M |
| A-31 | portfolio→thesis/watchlist | portfolio/service.py:200; pnl_service.py:346; position_sizing_service.py:352-353, 458; trade_usecase.py:398, 542 | high | backend-design:audit | 7 imports break portfolio/README "Does NOT import from thesis, watchlist". They also create a **thesis↔portfolio cycle** (thesis/pretrade_service.py:44, 260, 397 import portfolio). | Inject ports (for example `ThesisLookup` and `SignalLookup` protocols) from bootstrap, or replace the calls with events. Add the proposed portfolio contract. | High: touches trading and sizing paths. | L |
| A-32 | readmodel→market | readmodel/enrichment.py:26, 40-80; today_loop_digest.py:25, 60-66; position_board.py:136-163; dashboard_service.py:756-775 | medium | backend-design:audit | The readmodel fetches market data itself (bulk quotes and ticker context through the `platform.bootstrap` service locator), against readmodel/README "no market data fetching". There are no writes or AI calls in readmodel (grep for `session.add/commit/delete`, `insert`, `update` and `src.ai` agents finds none). | Either record an ADR that amends the README (enrichment is a sanctioned port), or inject a `PriceReader` protocol and stop importing bootstrap. | Low. | M |
| A-33 | ai→thesis/portfolio | ai/memory/investor_profile.py:325-336, 343, 419; ai/context_builder.py:219, 262, 288, 513, 545 | medium | backend-design:query-discipline | ai queries thesis and portfolio ORM models directly. `_count_active_theses` loads every row to compute `len()`. Together with thesis importing ai agents, this creates an **ai↔thesis cycle**. | ai should receive context DTOs from the thesis and portfolio facades (`get_portfolio_context` already exists). Use `func.count()` for counting. | Medium. | M/L |
| A-34 | ai | ai/agents/rrg_rotation.py:130-163 | medium | backend-design:audit | The rule-based fallback trading signal (BUY, REDUCE, AVOID from quadrant and momentum) lives in the AI agent, which is a market or trading rule. | Move it to `market.rrg_service.rule_signal()`. The agent only narrates. | Low. | S |
| A-35 | watchlist↔thesis | watchlist/thesis_score_query.py:54-55; review_outcome_reactor.py:154, 250; thesis/review_service.py:602 | medium | backend-design:audit | **Cycle:** watchlist imports `thesis.scoring_service` (business logic, against watchlist/README) and `thesis.models`, and thesis imports `watchlist.review_outcome_reactor`. | Have thesis emit `ThesisReviewedEvent` with watchlist subscribing, and have thesis expose a score query. | Medium. | M |
| A-36 | thesis | thesis/pretrade_service.py:41, 260, 340 | medium | backend-design:audit | Thesis imports the `watchlist`, `portfolio` and `briefing` **repositories** directly. | Use the public query facades (or ports injected through bootstrap). | Medium. | M |
| A-37 | lint config | .importlinter; thesis/__init__.py:28; watchlist/__init__.py:28 | low | backend-design:audit | The contracts forbid only `*.models`. Repositories are re-exported from package `__init__`, so `from src.thesis import ThesisRepository` evades any repository contract (rrg.py:33, thesis_crud.py:25, conviction_timeline.py:77, portfolio.py:348). | Add the 4 proposed contracts in §1, remove repositories from the public `__all__`, and use warn mode for one wave. | Low. | S |

Severity counts: 0 critical, 14 high, 17 medium, 6 low (37 findings).

What is already thin and fine: `api/routes/watchlist.py` CRUD, `today_loop.py`, `board.py`, `health.py`, `pretrade.py` (apart from A-18), `market.py`, and the CRUD and review handlers in `thesis.py` (l.179-363, 426-684, 716-832). On the bot side: `bot/commands/{pretrade, decision, reviews, market, health, help*, *_embeds}.py`, `discord_helper.py` (presentation only), the `*_subscriber.py` files, `brief_delivery.py`, and `app.py` (wiring only).

---

## 3. Per-file summary of route and command logic

The table below shows where business logic sits in the adapter files. Line references are in §2.

| file | lines | domain logic in the adapter | owner it should move to |
|---|---|---|---|
| api/routes/thesis.py | 832 | suggest context (A-15), scoring and precedence (A-16), cache invalidation (A-24), catch-all 503 (A-18), user-less timeline (A-17) | thesis.ScoringService / ThesisService; ai.ThesisSuggestAgent; readmodel.CacheSubscriber |
| api/routes/portfolio.py | 668 | post-commit snapshot orchestration (A-04), `_repo` access and history merge (A-05), sizing price fallback (A-29), inline DTOs (A-28) | portfolio.TradeUseCase / PnlService / PositionSizingService |
| api/routes/readmodel.py | 526 | scan triggered on GET (A-01), trades projection with direct repository (A-06), price enrichment repeated 5× (l.140-162, 182-193, 398-403, 424-431, 511-517), no user scope (A-17) | watchlist.ScanService; readmodel query objects |
| api/routes/derivatives.py | 392 | hedge valuation with direct repository (A-08), book aggregates (A-26) | portfolio.HedgeService / DerivativePositionService |
| api/routes/memory.py | 361 | repository use, JSON and regex parsing, verdict map (A-12) | ai.memory.MemoryService |
| api/routes/market.py | 347 | thin, apart from catch-all errors (A-18) | (none) |
| api/routes/decisions.py | 310 | missing authz, re-list to find pnl (A-14) | thesis.DecisionService |
| api/routes/plans.py | 277 | stop rule (A-09), explain payload (A-10), suggest and sort (A-11) | thesis.plan_service; ai.PlanExplainer |
| api/routes/rrg.py | 224 | whole orchestration (A-07) | market.RRGService; ai agent |
| api/routes/briefing.py | 163 | side-effecting GETs (A-25) | (none) |
| bot/commands/portfolio.py | 813 | link_thesis use case (A-03), lock-until rule (A-20), no snapshot refresh (A-04), raw errors (A-19) | portfolio.PortfolioService |
| bot/commands/thesis_crud.py | 302 | duplicated enrichment with repository (A-21) | readmodel.enrichment |
| bot/commands/briefing.py | 244 | composition root (A-22), false "recorded" confirmation (A-19) | platform.bootstrap |
| bot/commands/memory.py | 231 | repository and blob parsing (A-12) | ai.memory.MemoryService |
| bot/commands/conviction_timeline.py | 88 | user-less repository lookup (A-13) | thesis / readmodel |
| bot/signal_reaction_listener.py | 422 | 4-way orchestration, regex ticker, no dedupe (A-23) | core plus a domain idempotency key |

---

## 4. Dependency matrix (import statements, including lazy imports inside functions)

I parsed every `src/**/*.py` with Python `ast` and counted every `import src.X…` and `from src.X… import`, wherever it appears in the file. Imports within a segment are excluded.

| src \ dst | ai | api | bot | briefing | core | market | platform | portfolio | readmodel | thesis | watchlist | total |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **ai** | · | · | · | · | · | 1 | 34 | 2 | · | 7 | · | 44 |
| **api** | 13 | · | · | 1 | · | 20 | 24 | 12 | 17 | 14 | 4 | 105 |
| **bot** | 9 | · | · | 2 | · | 9 | 80 | 10 | 7 | 23 | 11 | 151 |
| **briefing** | 4 | · | · | · | · | · | 10 | 1 | · | · | 2 | 17 |
| **core** | 1 | · | · | · | · | · | 6 | · | · | 3 | 4 | 14 |
| **market** | · | · | · | · | · | · | 25 | · | · | · | · | 25 |
| **platform** | 10 | · | 1 | 1 | 1 | 10 | · | 2 | 4 | 3 | 1 | 33 |
| **portfolio** | · | · | · | · | · | 5 | 19 | · | · | 5 | 2 | 31 |
| **readmodel** | 2 | · | · | 1 | · | 2 | 20 | 4 | · | 25 | 5 | 59 |
| **thesis** | 8 | · | · | 1 | · | 1 | 29 | 3 | · | · | 2 | 44 |
| **watchlist** | · | · | · | · | · | · | 15 | · | · | 5 | · | 20 |

How these imports reach other segments:
- Almost every cross-segment import targets a submodule (`src.X.y`), not the package `__init__`. The exceptions are api→thesis (3 of 14), bot→thesis (5 of 23), bot→portfolio (1 of 10), bot→watchlist (2 of 11), ai→portfolio (1 of 2), briefing→portfolio (1 of 1) and platform→readmodel (1 of 4). In practice, segment public surfaces are not used.
- bot→platform has 80 imports, and most of them are `platform.bootstrap` getters, so `bootstrap` works as a service locator for the bot.
- platform→{ai, bot, briefing, core, market, portfolio, readmodel, thesis, watchlist} is `platform.bootstrap` wiring, which the existing contract explicitly ignores. It includes the platform→bot edge `bootstrap.py:262 → bot.brief_delivery`.

Segment cycles (excluding bootstrap):
- **ai ↔ thesis**: ai/context_builder.py and investor_profile.py import thesis; thesis/review_service.py, pretrade_service.py, decision_service.py and post_mortem_service.py import ai.
- **thesis ↔ portfolio**: thesis/pretrade_service.py imports portfolio; portfolio/trade_usecase.py, position_sizing_service.py, service.py and pnl_service.py import thesis.
- **thesis ↔ watchlist**: thesis/review_service.py:602 and pretrade_service.py:41 import watchlist; watchlist/thesis_score_query.py, review_outcome_reactor.py and proactive_watch_listener.py import thesis.

```mermaid
graph LR
  classDef adapter fill:#fde2e2,stroke:#c0392b
  classDef domain fill:#e2effd,stroke:#2c6fbb
  classDef infra fill:#eee,stroke:#777
  api:::adapter --> |13| ai
  api --> |20| market
  api --> |24| platform
  api --> |12| portfolio
  api --> |17| readmodel
  api --> |14| thesis
  api --> |4| watchlist
  api --> |1| briefing
  bot:::adapter --> |9| ai
  bot --> |9| market
  bot --> |80| platform
  bot --> |10| portfolio
  bot --> |7| readmodel
  bot --> |23| thesis
  bot --> |11| watchlist
  bot --> |2| briefing
  core:::domain --> |1| ai
  core --> |3| thesis
  core --> |4| watchlist
  core --> |6| platform
  briefing:::domain --> |4| ai
  briefing --> |1| portfolio
  briefing --> |2| watchlist
  briefing --> |10| platform
  readmodel:::domain --> |25| thesis
  readmodel --> |5| watchlist
  readmodel --> |4| portfolio
  readmodel --> |2| market
  readmodel --> |2| ai
  readmodel --> |1| briefing
  readmodel --> |20| platform
  thesis:::domain --> |8| ai
  thesis --> |3| portfolio
  thesis --> |2| watchlist
  thesis --> |1| market
  thesis --> |1| briefing
  thesis --> |29| platform
  portfolio:::domain --> |5| thesis
  portfolio --> |2| watchlist
  portfolio --> |5| market
  portfolio --> |19| platform
  watchlist:::domain --> |5| thesis
  watchlist --> |15| platform
  ai:::domain --> |7| thesis
  ai --> |2| portfolio
  ai --> |1| market
  ai --> |34| platform
  market:::domain --> |25| platform
  platform:::infra -. bootstrap .-> ai & market & thesis & readmodel & portfolio & bot
  linkStyle default stroke-width:1px
```

---

## 5. Files over 600 lines in `src/`

| file | lines | separate responsibilities in the file | proposed split |
|---|---|---|---|
| src/bot/scheduler.py | 1676 | 16 independent `tasks.loop` schedulers (briefing, scan, thesis maintenance, reminders, outcome filler, decision replay, memory, proactive watch, portfolio snapshot, EOD snapshot, EOD close capture, plan check, deriv sim, investor profile) plus market-hours helpers. `_collect_universe` (l.1475-1489) reads 3 repositories and duplicates `readmodel/universe_query.py`. | `bot/schedulers/{_base.py (loop + monitor + catch-up), briefing.py, watchlist_scan.py, thesis_maintenance.py, reminders.py, decisions.py (outcome filler + replay), memory.py (consolidator + investor profile), proactive_watch.py, portfolio_snapshots.py (intraday + EOD), eod_close.py, plans.py, deriv_sim.py}` and use `readmodel.universe_query` |
| src/market/baserate.py | 862 | pure stats engine (states, regimes, outcomes, posterior, path stats), track-record and calibration, and an async `BaseRateService` with a fundamentals port | `market/baserate/{model.py (dataclasses), engine.py (compute_states/analyze), track_record.py, service.py}` |
| src/thesis/decision_service.py | 845 | execution signals, pretrade advice logging and reconciliation, decision CRUD, outcome evaluation, replay and lesson persistence | `thesis/decisions/{log_service.py, pretrade_adherence.py, outcome_evaluator.py, replay_service.py}` |
| src/api/routes/thesis.py | 832 | suggest, thesis CRUD, health score, conviction, assumption CRUD, catalyst CRUD, reviews, recommendations | `api/routes/thesis/{__init__.py (router include), core.py, assumptions.py, catalysts.py, reviews.py, suggest.py}` |
| src/thesis/review_service.py | 824 | single-thesis AI review, stale-review batch, recommendations (list, apply, bulk), and hooks into the watchlist reactor and memory | `thesis/review/{review_service.py, batch_reviewer.py, recommendations.py}`, and replace the reactor call with an event |
| src/bot/commands/portfolio.py | 813 | buy, sell and correct cog; link_thesis use case; lock and unlock; dividend; portfolio views (trades and thesis); history formatting | `bot/commands/portfolio_trade.py (buy/sell/correct/dividend)`, `portfolio_position.py (lock/unlock/link)`, `portfolio_views.py (portfolio/history)` plus `portfolio_embeds.py`; link logic moves to `PortfolioService` |
| src/readmodel/thesis_query_service.py | 811 | theses list with market-context enrichment, detail with assumption history, upcoming catalysts, portfolio aggregate, conviction series, plus helpers (`_health_rank`, `_pnl_status`) | `readmodel/thesis/{list_query.py, detail_query.py, catalysts_query.py, aggregate_query.py, _shaping.py}` |
| src/readmodel/dashboard_service.py | 804 | cache facade and delegator, plus its own SQL for scan latest, brief latest and feedback summary, acted tickers, triggered alerts, recent signals (l.587-737), portfolio and attention | Keep `dashboard_service.py` as a facade only; add `readmodel/{brief_query.py, alerts_query.py, signals_query.py, scan_query.py}` |
| src/bot/discord_helper.py | 720 | colour and icon constants, formatters (VND, %, R:R, time), safe send/defer with retry, `EmbedBuilder` | `bot/ui/{theme.py, formatters.py, transport.py, embed_builder.py}` |
| src/market/registry.py | 699 | about 500 lines of static seed data (63 `SymbolInfo` entries), HTTP and DB loader, and the registry query API | `market/registry/{seed_data.py, loaders.py (VCI + DB provider), registry.py}` |
| src/watchlist/scan_service.py | 688 | scan DTOs and summaries, risk-appetite threshold, per-ticker detection, alert processing, signal-engine emit, snapshot persistence | `watchlist/scan/{result.py, detector.py, scan_service.py (orchestration), snapshot_repo usage}` |
| src/ai/context_builder.py | 684 | `InvestorContext` DTO, 7 isolated fetchers reaching into thesis, portfolio and memory, pattern-synthesis trigger with cooldown (l.~400-470), rendering | `ai/context/{model.py, fetchers.py (behind ports), synthesis_trigger.py, render.py}`; inject the thesis and portfolio facades |
| src/market/quote_service.py | 678 | `Quote` value object, adapter ABC, trading-hours guard, TTL and in-flight cache, DB persist and warm-load, `QuoteService` including EOD close capture | `market/quotes/{model.py, adapter.py, trading_hours.py, cache.py, persistence.py, service.py, eod_capture.py}` |
| src/portfolio/service.py | 674 | buy, sell, correct (avg cost), stock split and adjust, edit and lock with audit trail, dividends, list | `portfolio/{trading_service.py (buy/sell/correct), corporate_actions.py (split/dividend), position_admin.py (edit/lock/link)}` |
| src/briefing/service.py | 673 | morning and EOD orchestration, about 10 `_build_*_context` builders (pnl, sector allocation, thesis, risk, feedback, lessons, profile), snapshot persistence, feedback recording | `briefing/{service.py, context_builders.py, snapshot_store.py, feedback.py}` |
| src/api/routes/portfolio.py | 668 | buy/sell/adjust/edit/history/sizing routes, about 180 lines of inline DTOs, snapshot refresh helper | `api/dto/portfolio.py`; move the refresh to portfolio (A-04); add `api/routes/portfolio_history.py` |
