# Audit: scheduler, event bus, side effects, health (stock-agent)

Read-only audit, 2026-11-15. Lenses: idempotency-and-side-effects, observability-by-default, error-handling-as-design, incident thinking.
All claims below were verified by reading the code at the cited `file:line`. discord.py behavior was verified against the installed `discord.py 2.7.1` (`discord/ext/tasks/__init__.py`, `Loop._loop` and `_get_next_sleep_time`).

## 0. Runtime facts that drive most findings

1. **Two processes, one bus each.** `docker-compose.yml` runs `api` and `bot` as separate containers. Both call `bootstrap()` (`src/api/app.py:109`, `src/bot/app.py:47`), and each one starts its own in-process `EventBus` (`src/platform/bootstrap.py:231-233`) and registers its own listeners. Events never cross processes.
2. **How `discord.ext.tasks.loop(time=...)` behaves** (verified in the library source):
   - On start, the next run is the next configured time after now. A restart after the slot means **no run until tomorrow**: no catch-up, and also no double run.
   - If the body raises an exception outside `(OSError, GatewayNotFound, ConnectionClosed, aiohttp.ClientError, asyncio.TimeoutError)`, **the loop dies permanently**. `_has_failed=True`, and no scheduler sets an `error` handler.
   - If the body raises one of those listed exceptions, a time-based loop sleeps until the next slot (the run is skipped). An interval loop (`minutes=`) re-runs the body after a backoff.
   - An exception in `before_loop` kills the loop before it ever starts.
3. **`on_close` is not a discord.py event.** No `dispatch('close')` exists in the library, so `shutdown()` (`src/bot/app.py:88-91`) never runs in the bot. Even when it does run (API), it only stops the snapshot scheduler (`src/platform/bootstrap.py:375-383`). It does not drain the EventBus or close the AIClient. It also calls `await` on a sync `stop()`, which raises a TypeError that is swallowed.
4. **`SchedulerMonitor.set_alert_channel()` is never called.** The only `set_alert_channel` call is on `FeedbackLoopMonitor` (`src/bot/app.py:408`). As a result the "3 consecutive failures → Discord alert" path (`src/platform/scheduler_monitor.py:131-158`) **never sends**, because `_alert_channel` is always `None` (line 141).

## 1. Scheduled jobs

Times are ICT (UTC+7). "Weekday" means `now_utc.weekday() < 5` only: **no VN holiday check** unless the row says "trading cal". All time loops use tz-aware UTC `datetime.time`, so timezone conversion itself is correct. No job logs duration, and no job carries a run_id or correlation id.

| # | Job (monitor name) | Schedule ICT | Function `file:line` | Real owner segment | Side effects | Restart at slot+ε | Run ledger / dedup | Failure behaviour |
|---|---|---|---|---|---|---|---|---|
| J1 | `portfolio_snapshot.morning` | 08:15 wkdy | `PortfolioSnapshotScheduler._morning_task` scheduler.py:1154 → `_emit` 1164 | portfolio | publishes `PortfolioSnapshotRequestedEvent` → PnL calc (quote API), publishes `PortfolioSnapshotReadyEvent` **which has no subscriber**; may publish `PositionRiskBreachedEvent` (Discord) | skipped for the day | none | success is recorded when the event is enqueued, not when the work finishes |
| J2 | `investor_profile.snapshot` | 08:20 wkdy | `InvestorProfileScheduler._snapshot_task` :153 | ai.memory / thesis | DB write (InvestorProfileSnapshot), no AI | skipped | none (one row per run) | `get_investor_profile_service()` :161-163 is outside the try, so an exception there kills the loop |
| J3 | `briefing.morning` | 08:30 wkdy | `BriefingScheduler._morning_task` :229 → `_emit_brief` :249 | briefing | event → `BriefingListener` runs AI brief (Perplexity), DB commit, Discord send, `BriefingReadyEvent` | **skipped** (restart at 08:46 means no brief that day; never sent twice) | none; no "brief sent today" ledger | `record_success` at :278 runs when the event is enqueued. A failed AI call or Discord send only lands in in-memory dead letters, so the monitor stays green |
| J4 | `thesis.maintenance` | 08:30 wkdy (same tick as J3, so the "before brief" ordering is not guaranteed) | `ThesisMaintenanceScheduler._maintenance_task` :472 | thesis | DB write (auto-expire catalysts) + Discord embed | skipped | in-memory `_notified_catalyst_ids` (:448), lost on restart | `record_failure` (:509) is then overwritten by `record_success` (:539), so failures are masked. Notify errors are not recorded (:580) |
| J5 | `reminder.daily` / `reminder.weekly` | 08:00 wkdy / Mon 08:00 | `ReminderScheduler._daily_task` :631, `_weekly_task` :642 → `_run_reminders` :653 | watchlist | N Discord sends + `mark_sent` + one commit at the end (:691-696) | skipped | `mark_sent` in DB, but committed only after **all** sends | send #k failing rolls back mark_sent for 1..k-1, which were already delivered (at-least-once, duplicates on rerun) |
| J6 | `watchlist.scan` | every 15 min, `_in_market_hours` (trading cal, lunch excluded) | `WatchlistScanScheduler._scan_task` :327 | watchlist | DB (reactivate alerts, alert TRIGGERED, ON_SIGNAL reminders, snapshot), quote API, events (`SignalDetected`, `WatchlistScanCompleted`), Discord embed | **runs immediately on start** (interval loop is not clock-aligned), so a restart inside market hours re-scans | alerts move to TRIGGERED in DB; **strong_move signals have no dedup** and re-send every 15 min while the move persists | commit (:379) happens before send (:395). A failed send loses the alert, which stays TRIGGERED (at-most-once) |
| J7 | `proactive_watch.{morning,midday,pre_atc}` | 09:15 / 11:15 / 14:15 wkdy | `ProactiveWatchScheduler` :1034/:1046/:1058 → `_emit` :1070 | watchlist | event → `ProactiveWatchListener` runs scan + `AlertService.process_triggered` + commit → `ProactiveWatchAlertFiredEvent` → Discord batch | skipped | DB alert status only | success is recorded at enqueue time. It can race J6, which runs on the same alerts in another session |
| J8 | `memory.consolidate` | Sun 09:00 | `MemoryConsolidatorScheduler._consolidate_task` :934 | ai.memory | AI call (Perplexity) + DB MemorySnapshot | skipped (a weekly job, so a miss loses a full week) | none; `_maybe_consolidate` (memory_service.py:173) can also fire concurrently | `get_memory_consolidator()` :944 is outside the try |
| J9 | `market.eod_close_capture` | 14:50 + 15:05 (trading cal) | `EodCloseCaptureScheduler._task` :1399 → `_run` :1417 | market | VCI OHLCV/price board API, `market_quote_cache` upsert | **catch-up in `before_loop`** (:1406-1415) | in-memory `_captured_date` (:1425), lost on restart, so a restart re-captures (upsert, so harmless) | in-loop `asyncio.sleep(300)` retry (:1440). The 15:05 retry can finish after the outcome filler (J10) has read prices |
| J10 | `decision.outcome_fill` | 15:05 wkdy | `OutcomeFillerScheduler._fill_task` :748 | thesis | quote API, DB DecisionLog outcome | skipped | `outcome_pnl_pct IS NULL` filter | same slot as J9 run 2, so it can use pre-capture prices |
| J11 | (none, not monitored) `market.snapshot_scheduler` | 15:10 **every day incl. weekends** | `SnapshotScheduler._run` market/snapshot_scheduler.py:32,46 → `thesis/snapshot_job.py:21` | thesis | quote API, ThesisSnapshot insert | skipped | **no unique (thesis_id, day)**: `/run_snapshot` plus the scheduled run produce duplicate rows. Weekend runs write rows from stale prices | no try/except and no monitor. A DB error kills the loop silently |
| J12 | `decision.replay` | 15:15 wkdy | `DecisionReplayScheduler._replay_task` :820 → `thesis/decision_replay_scheduler.py:37` | thesis | quote API, **AI per decision** (ReplayAgent), DB commits per decision, Discord embed | skipped | `outcome_evaluated_at IS NULL`. This is committed **before** the AI call (decision_service.py:567), so a failed AI call never retries and the lesson is lost | no lock against manual `/run_replay_scheduler` (scheduler_trigger.py:48-77), so both runs pay for the AI calls twice |
| J13 | `portfolio.eod_snapshot` | 15:20 wkdy | `EodPortfolioSnapshotScheduler._eod_task` :1251 | portfolio | quote API, `position_daily_snapshots` upsert | catch-up via DB `has_snapshot_for_date` (:1263-1309), good. Weekday only, so it runs on holidays | upsert (eod_snapshot_service.py:7) | ok |
| J14 | `plan.check` | 15:30 (trading cal) | `PlanCheckScheduler._task` :1520 → `_run` :1531 | thesis | OHLCV/quote API, DB plan_light commit, Discord digest | catch-up in `before_loop` (:1524-1529) | DB `plan_light` diff (plan_service.py:165-172) is idempotent; in-memory `_ran_date` | `_notify` (:1549-1550, send :1584) is **unguarded**: a `discord.HTTPException` kills the loop forever, and the digest is lost because the light change is already committed |
| J15 | `deriv.sim` | every 5 min in derivatives slots | `DerivSimScheduler._task` :1614 → `run_once` :1631 | portfolio (deriv) | derivatives quote API, DB commit (:1649), Discord per user (:1674) | runs immediately on start | depends on `DerivSimService.run_tick` (not verified) | send failure is only logged (:1676), so the event is lost |

Stale documentation: the module docstring (scheduler.py:6-22) lists `ThesisDriftScheduler` (now an empty section at :589-596) and omits J9, J11, J14 and J15. `_MARKET_OPEN_UTC/_CLOSE_UTC` (:95-96) are dead code.

### Proposed split (scheduler.py becomes registration only)

Target: `src/bot/scheduler.py` (or `src/platform/scheduling.py`) keeps one generic `ScheduledJob(name, times|interval, calendar, fn, catchup_policy)` runner. The runner owns `wait_until_ready`, weekday and trading-calendar gating, the run ledger, start/end/duration logs and the monitor. Each segment exposes an `async def run_<job>(ctx) -> JobResult` with no Discord imports, and Discord delivery goes through a bot-side `Notifier` port.

| Segment | Jobs moving there (as `run_*` use-cases) |
|---|---|
| market | J9 EodCloseCapture (`market/jobs/eod_close.py`) and the `SnapshotScheduler` shim (delete it and use the generic runner) |
| thesis | J4 maintenance, J10 outcome filler, J11 thesis snapshot (already `thesis/snapshot_job.py`), J12 decision replay (already `thesis/decision_replay_scheduler.py`; move the Discord embed out), J14 plan check |
| watchlist | J5 reminders, J6 scan, J7 proactive watch (request + listener already in watchlist) |
| briefing | J3 morning/EOD (listener already in briefing; the job should call the use-case directly and drop the event hop) |
| portfolio | J1 portfolio snapshot (or delete it: its output event has no consumer), J13 EOD snapshot, J15 deriv sim |
| ai.memory | J2 investor profile, J8 memory consolidate |
| bot | registration table plus `Notifier` (channel routing, dedup nonce), nothing else |

## 2. Event bus

`src/platform/event_bus.py`: a single `asyncio.Queue` (unbounded, :67) and **one worker** (:169, :182-189) that dispatches events and their handlers **serially** (:204-206).

- **Ordering:** FIFO per process. Handlers for one event run in registration order. Head-of-line blocking applies: a 60–120 s AI brief (J3), a post-mortem AI call or a thesis-review AI call delays every other event, including Discord alert fan-out.
- **Isolation:** each handler is wrapped in `try/except Exception` (:205-215), so one subscriber's exception does not stop the others or the worker. `CancelledError` is not caught.
- **Failures:** they go to `_dead_letters`, an in-memory list that grows without bound (:215). It has no retry and no persistence, and nothing reads it: `dead_letters`/`stats()` are unused outside the bus. Logging uses **stdlib `logging`** (:26), not structlog, so these logs are not JSON and carry no fields.
- **Dedup:** `(type, dedup_key)` in an in-memory dict (:126-137), unbounded and never pruned, **per process**. The key is recorded **at publish time, before delivery**: if the handler fails (Discord down), retries are suppressed for the whole window (60 min default, 6 h for position risk). The dedup resets on restart, so alerts re-fire after a restart.
- **Delivery semantics:** fire-and-forget, in-memory, at-most-once. Queued events are lost on crash or SIGTERM, and the bus is never drained, since `stop()` is never called (§0.3). `_dispatch` matches the exact type only (:192). An event with no handler logs a WARNING and is dropped.
- **Dual-write:** several publishers run **before the DB commit** (rows marked "pre-commit" below). Two of them (`asyncio.create_task(_publish())`) also drop the task reference, so the task can be garbage-collected.

### Event table

| Event | Publisher(s) `file:line` | Commit timing | Subscriber(s) `file:line` | Side effect |
|---|---|---|---|---|
| BriefingRequestedEvent | bot/scheduler.py:271 | n/a | briefing/briefing_listener.py:62 (`_handle` :66) | AI brief, DB commit, Discord send (bot/brief_delivery.py:59), publishes BriefingReadyEvent |
| BriefingReadyEvent | briefing/briefing_listener.py:117 | after commit | readmodel/cache_subscriber.py:104 | invalidates the bot process's in-memory cache only; **the API's dashboard cache is never invalidated** |
| ProactiveWatchRequestedEvent | bot/scheduler.py:1086 | n/a | watchlist/proactive_watch_listener.py:54 | scan (quote API), alert TRIGGERED + commit, publishes AlertFired ×N |
| ProactiveWatchAlertFiredEvent | watchlist/proactive_watch_listener.py:121 | after commit | bot/proactive_watch_subscriber.py:93 | 2 s batch (in-memory task), Discord send. A failed send is logged and lost |
| SignalDetectedEvent | watchlist/scan_service.py:602 (dedup_key) | **pre-commit** (inside `scan_user`) | **none**, so a WARNING "No handlers" per signal | dropped. scan_service.py:598 calls `session.rollback()` on a persist failure, which discards the caller's whole pending transaction |
| WatchlistScanCompletedEvent | watchlist/scan_service.py:625 | **pre-commit** | readmodel/cache_subscriber.py:83 | bot-process cache invalidation only |
| PortfolioSnapshotRequestedEvent | bot/scheduler.py:1184 | n/a | portfolio/snapshot_listener.py:50 | PnL (quote API), may emit PositionRisk, publishes ReadyEvent |
| PortfolioSnapshotReadyEvent | portfolio/snapshot_listener.py:106 | n/a | **none** (the `IntelligenceEngineListener` in the docs no longer exists) | dropped daily; J1 is wasted work |
| PositionRiskBreachedEvent | portfolio/pnl_service.py:412 (dedup 6 h) | read path | bot/position_risk_subscriber.py:60 (bot only) | Discord send. In the API process (dashboard PnL) there is no subscriber, so it is dropped. Fires even when `price_stale` |
| ThesisClosedEvent | thesis/service.py:88 (`close`/`invalidate` :187/:197); watchlist/review_outcome_reactor.py:297 | **pre-commit** (repo `save` only flushes, repository.py:243; callers commit later, api/deps.py:52 and bot/commands/base.py:79) | thesis/post_mortem_service.py:48 | AI post-mortem (Perplexity), publishes PostMortemReady |
| ThesisPostMortemReadyEvent | thesis/post_mortem_service.py:131 | n/a | ai/memory_injection_listener.py:48; bot/post_mortem_subscriber.py:51 (bot only) | DB memory append; Discord embed. **When the close comes from the API, the Discord embed is never sent**, because the API process has no bot subscriber |
| ThesisReviewRequestedEvent | thesis/decision_service.py:715 (after `persist_lesson` commit) | after commit | thesis/thesis_review_listener.py:112 | AI review. **The listener's session is never committed** (`_open_session` :291-294; ReviewService and repo only flush), so the review, the thesis status change and the watchlist reactor writes are rolled back |
| ThesisInvalidatedEvent | thesis/thesis_review_listener.py:266 (dedup 60 min) | **after a rollback** (see above) | bot/invalidation_subscriber.py:48 | Discord "Thesis invalidated" for a change that was never persisted |
| UserActionEvent | portfolio/trade_usecase.py:341 (via `create_task`, :360); bot/signal_reaction_listener.py:392 (`create_task`, :409) | **pre-commit** (the trade is committed by the caller later; the docstring at trade_usecase.py:19 says "after trade commits", which is false) | core/user_action_listener.py:69 | thesis `mark_closed` (which publishes ThesisClosed), watchlist mutations, memory, PretradeAdviceReconciled |
| PretradeAdviceReconciledEvent | core/user_action_listener.py:246 | after its own session | ai/memory/feedback_ledger.py:54 | DB UserBehaviorLog |
| BriefFeedbackRecordedEvent | briefing/service.py:246 | **pre-commit** (`save_feedback` then publish; caller commits) | ai/memory/feedback_ledger.py:53 | DB UserBehaviorLog (a duplicate row if the caller rolls back) |

Other fire-and-forget work that bypasses the bus: `trade_usecase._dispatch_replay` (trade_usecase.py:483) runs ReplayAgent (AI) with the **request's `self._session`**, which is closed when the request ends. Also `replay.py:201` (`create_task(LessonService.persist_replay)`) and `memory_service.py:173`. None of these tasks are kept by reference or tracked.

### Mermaid

```mermaid
flowchart LR
  subgraph BOT[bot process]
    S3[J3 Briefing 08:30/15:00] -->|BriefingRequested| BL[briefing.BriefingListener]
    BL -->|AI + DB + Discord| D1[(Discord)]
    BL -->|BriefingReady| CS[readmodel.CacheSubscriber]
    S7[J7 ProactiveWatch 09:15/11:15/14:15] -->|ProactiveWatchRequested| PWL[watchlist.ProactiveWatchListener]
    PWL -->|scan| SS[ScanService]
    S6[J6 WatchlistScan 15m] --> SS
    SS -->|SignalDetected| X1((no subscriber))
    SS -->|WatchlistScanCompleted| CS
    PWL -->|AlertFired xN| PWS[bot.ProactiveWatchSubscriber] --> D1
    S1[J1 PortfolioSnapshot 08:15] -->|PortfolioSnapshotRequested| PSL[portfolio.SnapshotListener]
    PSL -->|PortfolioSnapshotReady| X2((no subscriber))
    PSL -.->|via PnlService| PR[PositionRiskBreached] --> PRS[bot.PositionRiskSubscriber] --> D1
    J12[J12 DecisionReplay / replay cmd] -.->|ThesisReviewRequested| TRL[thesis.ThesisReviewListener]
    TRL -->|AI review, NO COMMIT| TRL
    TRL -->|ThesisInvalidated| IS[bot.InvalidationSubscriber] --> D1
    TRL -.->|reactor: ThesisClosed| PM
    TS[ThesisService.close/invalidate] -->|ThesisClosed pre-commit| PM[thesis.PostMortemService AI]
    PM -->|PostMortemReady| MIL[ai.MemoryInjectionListener]
    PM -->|PostMortemReady| PMS[bot.PostMortemSubscriber] --> D1
    TU[TradeUseCase / reaction] -->|UserAction pre-commit, create_task| UAL[core.UserActionListener]
    UAL -->|mark_closed| TS
    UAL -->|PretradeAdviceReconciled| FL[ai.FeedbackLedger]
    BS[BriefingService.record_feedback] -->|BriefFeedbackRecorded| FL
  end
  subgraph API[api process - separate bus]
    TS2[ThesisService.close via API] -->|ThesisClosed| PM2[PostMortemService AI]
    PM2 -->|PostMortemReady| MIL2[MemoryInjection]
    PM2 -.->|no bot subscriber| X3((Discord embed lost))
    PNL2[PnlService dashboard] -.->|PositionRisk| X4((no subscriber))
  end
```

## 3. Delivery: Discord, AI, market adapters

**Discord.** There is no shared send helper with idempotency. `discord_helper.py` only wraps interaction responses (:386-593). There are 14 raw `channel.send` call sites (schedulers, subscribers, monitor). None pass a dedup `nonce` or record a "sent" ledger. discord.py retries 429s internally.

**Duplicate-send risks:**
- J6 strong_move re-sends every 15 min, and again on every restart.
- J6 and J7 can race on the same ACTIVE alert in separate sessions.
- J5 partial-batch rollback.
- Running two bot replicas (rolling deploy, dev and prod on one token) duplicates everything, because there is no leader lock or run ledger.

**Lost-send risks (more common):** J6, J14, J15, AlertFired, PositionRisk, Invalidation and PostMortem all commit state before sending and only log a failed send.

**AI (`src/ai/client.py`):**
- Single `AIClient` singleton (bootstrap.py:111), httpx timeout 60 s (:76).
- tenacity retries only on 429/5xx/timeout: `stop_after_attempt(2)`, exp backoff 2–8 s (:100-105). `Retry-After` is ignored. Network `RequestError` and JSON-parse failures are not retried.
- Retrying a timed-out POST can bill a completion twice.
- **No circuit breaker, no cost or token budget.** Usage is logged only at DEBUG (:167-171), with no latency or per-agent cost fields.
- **No cache in use.** `src/ai/prompt_cache.py` exists but nothing imports it.
- All Perplexity traffic goes through `AIClient`. Nobody builds a raw httpx client to Perplexity, and there is no OpenAI usage. Call sites: `chat()` / `structured_call()` in ai/agents/{briefing, replay, plan_explainer, rrg_rotation, pretrade, suggest_agent}, ai/memory/consolidator, and thesis/post_mortem_service.py:109 (a non-ai segment calling `AIClient.chat` directly, which is a boundary leak). The low-level `chat_completion()` is called directly from ai/agents/portfolio_risk_narrator.py:174 and ai/agents/thesis_review.py:203.

**Market adapters:**
- `http_guard.py` has a per-host token bucket (:63-74, limits :87-92) and treats 403/429 as a 5-min host block. It honours `Retry-After` given in seconds (not HTTP-date) (:76-85).
- `guarded_request` is used by vci, kbs, vci_ohlcv, vndirect, fundamentals and registry_loader. Timeouts are 10 s (adapters) and 15 s (fundamentals).
- There is no per-request retry. Resilience comes from `ChainedAdapter` fallback (chained.py:70-117), and fallback is disabled during market hours when `fallback_allowed` returns False.
- **Guards are per process.** API and bot each hold `_guards` (:94), so the real request rate to a CTCK is up to 2× the configured limit, and a 403 seen by one process does not pause the other.
- `guard_status()` (:106) exists but no health endpoint uses it.

## 4. Healthchecks

- `GET /health` (api/routes/health.py:21) is liveness only: a constant 200 with no I/O. docker-compose uses it as the container healthcheck, so a wedged DB or a dead event-bus worker still reports healthy.
- `GET /ready` (:31 → platform/health.py:41-75) is a real `SELECT 1`, but it has **no timeout**, so a hung pool blocks the probe. It also only checks that 4 singletons are non-None. It does not check event-bus worker liveness, queue depth, dead letters, market host guard state, AI reachability, or scheduler freshness.
- **The bot container has no healthcheck at all** (docker-compose bot service). The `/health` slash command (bot/commands/health.py) shows only the in-memory SchedulerMonitor. A loop that died (J11, J14, or J2/J8 exceptions outside the try) keeps showing its last status and is never flagged as stale.
- `/api/v1/me` sits on the health router without auth and returns `owner_user_id`.

## 5. Secrets in logs

No logger call takes `discord_token`, `perplexity_api_key`, `settings` or an Authorization header as an argument (grep across src). httpx and sqlalchemy loggers are capped at WARNING (platform/logging.py:13-18). The Bearer header is set only on the httpx client (ai/client.py:82).

Residual risks:
- `discord_token` and `perplexity_api_key` are plain `str`, not `SecretStr` (config.py:25,33), so any future `logger.info(settings=...)` or repr in a traceback would leak them.
- There is no redaction processor in structlog.
- `AIError` embeds the full `response.text` (:164) and the raw model output (:239) into exception strings, which then propagate into `logger.error(error=str(exc))` and into the SchedulerMonitor Discord embed. This is not a credential leak, but it puts unbounded third-party text into logs and Discord.

## 6. Findings

Severity: Critical, High, Medium or Low. Effort: S (under 1 day), M (1–3 days) or L (more than 3 days). Skill: IDEM = idempotency-and-side-effects, OBS = observability-by-default, ERR = error-handling-as-design, INC = incident thinking.

| ID | Segment | file:line | Sev | Skill | Finding | Recommendation | Risk if unfixed | Effort |
|---|---|---|---|---|---|---|---|---|
| S-01 | thesis | thesis/thesis_review_listener.py:291-294, 183; thesis/review_service.py (no commit); repository.py:312-317 | **Critical** | ERR/IDEM | The ThesisReviewListener session never commits, so the AI review, the thesis status and score, and the watchlist reactor mutations are rolled back. `ThesisInvalidatedEvent` and the reactor's `ThesisClosedEvent` are still published | Commit in `_run_review` after `review_thesis`, and publish events only after the commit succeeds (outbox) | Phantom "Thesis invalidated" alerts and post-mortems for theses still ACTIVE in the DB; AI cost wasted | S |
| S-02 | platform | platform/scheduler_monitor.py:84-87,141; bot/app.py (no call) | **High** | OBS/INC | `SchedulerMonitor.set_alert_channel` is never called, so consecutive-failure alerts never reach Discord | Call `get_monitor().set_alert_channel(...)` in `on_ready`, and add a test that asserts it is wired | Jobs fail silently for days | S |
| S-03 | platform | platform/event_bus.py:107-141,182-215 | **High** | IDEM/INC | The bus is in-memory and at-most-once: events are lost on crash or SIGTERM, dead letters are in-memory and never read or retried, and the dedup key is set before delivery, which suppresses retries | Add a DB outbox table (`event_outbox` with status/attempts) written in the producer's transaction plus a relay worker; persist dead letters, expose them in `/ready`, and set dedup on successful handling | Lost alerts and briefs, invisible failures | L |
| S-04 | thesis / portfolio / briefing / watchlist | thesis/service.py:180-198 (publish after flush, before caller commit); portfolio/trade_usecase.py:331-360; briefing/service.py:236-248; watchlist/scan_service.py:598,602,625 | **High** | IDEM | Dual-write: events are published before commit. ThesisClosed triggers an AI post-mortem even if the close rolls back. UserAction is scheduled via `create_task` before the trade commits, so listener sessions race the uncommitted trade. scan_service calls `session.rollback()` mid-transaction, which discards the caller's alert and reminder changes | Use an outbox, or `session.info["after_commit"]` hooks that publish post-commit; remove the rollback inside `_emit_events` (use a SAVEPOINT via `begin_nested`) | Inconsistent thesis, memory and feedback state | M |
| S-05 | platform / ops | bot/app.py:88-91; platform/bootstrap.py:375-383 | **High** | INC/ERR | `on_close` is not a discord.py event, so bot shutdown never runs. `shutdown()` doesn't drain the bus, cancel loops or `aclose` the AIClient, and it awaits the sync `stop()` (TypeError swallowed) | Install SIGTERM handlers, call `bot.close()` and then `shutdown()`; drain the bus with a timeout; fix the `stop()` await | In-flight events and sends lost on every deploy | S |
| S-06 | bot (all jobs) | scheduler.py:153-1676 (all `tasks.loop(time=...)`) | **High** | IDEM/INC | No run ledger and no catch-up for J1–J8, J10–J12: a restart after the slot skips the day (morning brief, replay, weekly memory). Catch-up exists only for J9, J13 and J14, and for J9 and J14 it relies on in-memory state | Add a `job_runs(job, run_date, status, started_at, finished_at, error)` table with a unique (job, run_date); give the generic runner "catch-up if not done today and before cutoff" plus a claim-row lock, which also prevents double runs across replicas | Missed briefs and replays after restarts; duplicates if 2 replicas | M |
| S-07 | bot | scheduler.py:1549-1550,1571-1584 (PlanCheck); :161-163 (InvestorProfile); :942-944 (Memory); market/snapshot_scheduler.py:46-48 | **High** | ERR | Exceptions outside a try kill a `tasks.loop` permanently (discord.py `_has_failed`). PlanCheck `_notify` is unguarded and runs after commit and after `_ran_date` is set, so the digest is lost and the loop dies. SnapshotScheduler has no try at all and no monitor | Wrap every job body in a runner that catches, logs, records to the monitor and never raises; add `@loop.error` handlers and `is_running()` checks in health | A silently dead daily job, invisible in `/health` | S |
| S-08 | bot / platform | scheduler.py:278,1094,1194; scheduler_monitor.py:105-111 | Medium | OBS | Event-emitting jobs (J1, J3, J7) record success when the event is enqueued, so a failed brief still shows green. ThesisMaintenance overwrites `record_failure` with `record_success` (:509 → :539). The monitor has no staleness check | Record the outcome in the handler (or via the job ledger), and add `expected_interval` per task so health flags "no success in > N" | False-green health during incidents | S |
| S-09 | bot | all jobs | Medium | OBS | No job logs start, end or duration, or carries a run_id. structlog lacks `merge_contextvars`. event_bus and thesis_review_listener use stdlib `logging` (non-JSON, `extra=` dropped) | Generic runner: `bind_contextvars(job=, run_id=)`, log `job.started/finished` with `duration_ms` and `outcome`; switch the stdlib loggers to `get_logger` | Slow 3 a.m. debugging | S |
| S-10 | platform | platform/event_bus.py:182-206 | Medium | INC | One worker runs all handlers serially, so AI-heavy handlers (brief, post-mortem, review) block alert fan-out (head-of-line blocking) | Run handlers per-subscriber with a bounded `TaskGroup`/semaphore and per-handler timeouts, or give AI handlers their own queue | Delayed risk and alert notifications at 08:30 and 15:00 | M |
| S-11 | watchlist | scheduler.py:381-395; scan_service.py:394-402 | Medium | IDEM | strong_move signals have no persisted dedup, so the same ticker is re-posted every 15 min and again on each restart (the interval loop runs immediately). J6 and J7 can race on the same ACTIVE alert in separate sessions | Keep a `notified_signals(ticker, kind, session_date)` table or reuse the bus dedup_key; lock alerts with `SELECT ... FOR UPDATE SKIP LOCKED` or a status CAS (`UPDATE ... WHERE status='ACTIVE'`) | Alert fatigue, duplicate alerts | M |
| S-12 | watchlist | scheduler.py:691-696 | Medium | IDEM | Reminders: send, then `mark_sent`, with one commit at the end. A failure on send k rolls back marks for messages already delivered | Commit per reminder (mark before send, with an outbox) or use a `sent_at` claim | Duplicate reminders | S |
| S-13 | thesis | thesis/decision_service.py:567 → 581; decision_replay_scheduler.py:79-101; bot/commands/scheduler_trigger.py:48-77 | Medium | IDEM/ERR | Replay commits `outcome_evaluated_at` before the AI analysis, so a failed AI call never retries and the lesson is lost. A manual `/run_replay_scheduler` concurrent with 15:15 double-spends AI | Add a `lesson_status` column (pending/done/failed with attempts); claim rows with `FOR UPDATE SKIP LOCKED`; take a job lock that is shared with the manual trigger | Lost learning loop, duplicate AI cost | M |
| S-14 | thesis / market | market/snapshot_scheduler.py:32; thesis/snapshot_service.py:102-113; migrations 0001 (no unique) | Medium | IDEM | The thesis snapshot runs on weekends and holidays (no gate), has no unique (thesis_id, date), and `/run_snapshot` duplicates rows. It also has no monitor and no error handling | Gate on the trading calendar; add a unique index on (thesis_id, snapshot_date) and upsert; register it with the monitor | Polluted backtesting data | S |
| S-15 | bot | J1–J5, J7, J8, J10, J12, J13 (weekday-only gates) | Medium | INC | Only J6, J9, J14 and J15 use `VNTradingCalendar`. Briefs (AI cost), proactive scans and EOD snapshots run on Tết and other public holidays | Put the calendar gate in the generic runner (`calendar="trading"`) | Wasted AI and API calls, stale-price snapshots | S |
| S-16 | api / readmodel | readmodel/cache_subscriber.py:83-104; docker-compose (api and bot are separate) | Medium | IDEM | Cache-invalidation events from the bot (scan, brief) never reach the API process's cache. A post-mortem Discord embed for API-initiated closes is never sent, and PositionRisk from dashboard PnL is dropped | Use a cross-process transport (Postgres LISTEN/NOTIFY or the outbox relay), or TTL-only caching; register Discord-facing subscribers in exactly one process deliberately | Stale dashboard, missing notifications | M |
| S-17 | portfolio | portfolio/snapshot_listener.py:96-106; scheduler.py:1113-1202 | Low | OBS | `PortfolioSnapshotReadyEvent` has no subscriber (the IntelligenceEngine was removed), so J1 runs daily for nothing and logs "No handlers" | Delete J1, or wire a consumer | Noise | S |
| S-18 | portfolio | portfolio/trade_usecase.py:476-483; ai/agents/replay.py:201; ai/memory/memory_service.py:173 | Medium | ERR | Untracked `create_task`/`ensure_future` (they can be garbage-collected and exceptions are lost). `_dispatch_replay` uses the request session after it is closed | Keep a task set with `add_done_callback`, open a fresh session inside the task, or route through the outbox | Silent replay loss, session errors | S |
| S-19 | ai | ai/client.py:76-172 | Medium | ERR/OBS | No circuit breaker, no daily cost or token budget, and `Retry-After` is ignored. Retrying a timed-out POST can double-bill. Usage is logged at DEBUG only. PromptCache is unused | Log `ai.call` at INFO with agent, model, latency_ms, tokens and status; add a breaker (open after N failures for T s) and a daily token budget guard; honour Retry-After | Runaway cost, cascading slow handlers | M |
| S-20 | thesis | thesis/post_mortem_service.py:109 | Low | (boundary) | A non-ai segment calls `AIClient.chat` directly instead of using an agent facade (the client docstring forbids this) | Move it to `ai/agents/post_mortem.py` | Inconsistent prompt and cost control | S |
| S-21 | market | market/adapters/http_guard.py:94-124 | Medium | INC | Rate-limit guards are per process (API and bot), so the effective rate to the CTCK is about 2× and a 403 block is not shared. HTTP-date `Retry-After` is ignored | Share block state (a DB row or Redis), or route all market fetches through one process; parse HTTP-date | IP bans from VCI/KBS | M |
| S-22 | platform / api | platform/health.py:41-75; api/routes/health.py:21-38; docker-compose (bot has no healthcheck) | Medium | OBS | `/health` is a constant 200 (the compose healthcheck uses it); `/ready` runs a DB ping with no timeout and only checks that singletons are non-None. Nothing checks the bus worker, dead letters, guard blocks or scheduler freshness, and the bot has no probe | Add `asyncio.wait_for(…, 2s)`; add bus worker `done()`, queue depth, dead-letter count, `guard_status()` and the stalest job age; give the bot a heartbeat file or HTTP probe; point compose at `/ready` | Containers healthy while broken | S |
| S-23 | bot | scheduler.py:1355-1357,1440 vs :714; :417 vs :201 | Low | INC | Same-slot ordering assumptions: outcome filler (15:05) runs alongside the second close capture (15:05, plus a possible 5-min retry), and maintenance and the morning brief both fire at 08:30 although the docs say "before brief" | Chain the dependent steps explicitly (capture → filler → replay → snapshot) in a single pipeline job, or offset by minutes and check the ledger for the predecessor | Wrong close prices in outcomes | S |
| S-24 | platform | platform/config.py:25,33; ai/client.py:164,239 | Low | OBS (security) | The token and API key are plain `str`, with no structlog redaction processor. AIError embeds raw third-party bodies, which flow into logs and the Discord monitor embed | Use `SecretStr`; add a redaction processor for `*token*`, `*key*` and `authorization`; truncate error bodies | Future secret leak, log bloat | S |
| S-25 | bot | scheduler.py:6-22, 95-96, 589-596 | Low | OBS | The docstring job list is stale (ThesisDrift is gone; 4 jobs are missing) and there are dead constants | Generate the job list from the registration table | Misleading runbooks | S |
| S-26 | api | api/routes/health.py:41-52 | Low | (security) | Unauthenticated `/api/v1/me` returns `owner_user_id` | Move it behind auth | Identifier disclosure | S |
