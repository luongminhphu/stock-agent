---
name: stock-backend
description: Use when changing Python code under src/ in stock-agent (FastAPI routes, Discord cogs, domain services, readmodel queries, jobs, events, outbox, AI calls, models or Alembic migrations). Covers the segment boundaries and the 9 blocking import-linter contracts, the 2-segments-per-PR rule, ports wired in platform.bootstrap, side effects after commit and through the outbox, scheduled jobs, readmodel savepoints, API error and DTO rules, characterization tests, migration rules and the pending owner decisions (Q4 Decimal, Q5 settled price).
---

# stock-backend — rules for `src/`

Read first: `CLAUDE.md`, the segment's `src/<segment>/README.md`, and for events
`docs/architecture/events.md` (index: `docs/architecture/README.md`). Apply the
`backend-design:*` skills (security-discipline on every diff; migration-safety for Alembic;
idempotency-and-side-effects for jobs, events, Discord and AI).

## Segments and contracts

Segments: `ai api bot briefing core market platform portfolio readmodel thesis watchlist`.
`api` and `bot` are thin adapters: validate, call a service or readmodel, return a DTO or embed.

`.importlinter` has **9 blocking contracts** (`PYTHONPATH=. lint-imports --no-cache`):

| Contract | Meaning |
|---|---|
| `platform-independent` | `platform` imports no segment; only `platform.bootstrap` may (composition root) |
| `adapters-no-orm` | `api`/`bot` do not import `*.models` |
| `adapters-no-repository` | `api`/`bot` do not import `*.repository`; simple reads go through `readmodel/lookups.py` |
| `domain-no-adapters` | domain segments and readmodel do not import `api`/`bot` |
| `market-upstream` | `market` imports no readmodel/thesis/portfolio/briefing/watchlist |
| `domain-no-ai-client` | only `ai.agents` imports `ai.client` |
| `readmodel-read-only` | readmodel imports no `ai.agents`, `ai.client`, `market.adapters`, `platform.bootstrap` |
| `ai-no-domain` | `ai` imports no thesis/watchlist/portfolio/briefing |
| `portfolio-independent` | `portfolio` imports no thesis/watchlist/briefing/ai |

Never add `ignore_imports` to make a contract pass. One PR per piece of work; before opening it
run `pytest`, `ruff check src tests`, `PYTHONPATH=. lint-imports --no-cache` (and `node --test` for
UI changes). CI runs only after merge to `main` and never blocks a PR.

## Ports instead of imports

- `portfolio/ports.py`: `ThesisLookup`, `SignalLookup` Protocols. Adapters live in the owning
  segment (`thesis/portfolio_lookup.py`, `watchlist/portfolio_signal_lookup.py`) and are wired in
  `platform/bootstrap.py` (`get_thesis_lookup`, `get_signal_lookup`).
- `ai/context_ports.py`: `ThesisContextSource`, `PortfolioContextSource` bundled in
  `DomainContextSources`; implemented by `thesis/ai_context.py` and `portfolio/ai_context.py`,
  wired by `bootstrap.get_ai_context_sources()`. `ContextBuilder` / `InvestorProfileService`
  take `sources=`.
- readmodel never resolves services itself: the api route (or bot) passes `quote_service`,
  `session_factory` etc. into the query's constructor (see `readmodel/board_screen.py`).
- Shared composition: `bootstrap.build_briefing_service(session, full_context=...)`; api and bot
  both use the full context (Q6 approved).

## Readmodel

- Read-only: no `add/commit/delete`. One aggregate query per screen (`*_screen.py`), one session
  per request (D-22); do not hold a transaction across a quote fetch.
- Each **optional** source runs in `async with session.begin_nested():` (SAVEPOINT, D-21) so one
  failing query does not poison the rest on PostgreSQL. Report it in `meta.partial`, never with
  exception text. Covered on Postgres by `tests/readmodel/test_savepoint_sources.py`.
- Prices for P&L, outcomes and every panel use `Quote.settled_price` (close once the session is
  settled, else the live price) — one rule everywhere (Q5 / D-19).
- Cache eviction after a write: `cache_subscriber.invalidate_after_commit(session, user_id, ...)`
  (D-28). The cache is per process; API and bot do not share it.

## Side effects

- An event describing a DB change: `publish_after_commit(session, event)`
  (`platform/event_bus.py`), dropped on rollback. Never `await bus.publish(...)` before `commit()`.
- Background work that needs committed rows: `spawn_after_commit(session, factory)`; the
  coroutine opens its **own** session.
- The bus is in-memory, per process, at most once. External side effects (Discord, paid AI)
  belong in the **outbox** (`platform/outbox.py`, table from `0014_outbox`):
  1. Define the kind and payload in the owning segment (example: `thesis/notifications.py`).
  2. `await enqueue_outbox(session, kind, dedup_key, payload)` in the **same transaction** as the
     business write; `UNIQUE(kind, dedup_key)` makes re-enqueue a no-op. No secrets in payload.
  3. Register the handler with `register_outbox_handler(kind, fn)` during bot wiring (example:
     `bot/invalidation_subscriber.py`). The handler must raise on failure so the row is retried.
  4. `bot.scheduler.OutboxWorker` runs `run_outbox_once` every 20 s (SKIP LOCKED, backoff,
     8 attempts). Delivery is at least once: handlers tolerate a rare duplicate.
- New event or outbox kind: update `docs/architecture/events.md` in the same PR.

## Scheduled jobs

- Logic lives in `src/<segment>/jobs.py` (thesis, watchlist, portfolio, market, briefing,
  `ai/memory/jobs.py`): open its own session, run the use case, commit, let errors propagate.
- `src/bot/scheduler.py` only registers times: a `JobSpec(name, calendar, once_per_day, slot_ict,
  catchup_until_ict)` and a `tasks.loop` method decorated with `@guarded(JOB_X)`
  (`platform/scheduling.py`: VN trading calendar, `job_runs` ledger, catch-up, never raises).
  Manual triggers go through `run_job(...)`.
- **Every JobSpec in `bot/scheduler.py` must be listed in its module docstring as `[name]`**;
  `tests/bot/test_scheduler_ordering.py` enforces it and the same-slot ordering.
- Jobs that must not run before another one finishes are chained, not placed on the same clock
  (outcome fill runs after the 15:05 close capture succeeds).

## API and Discord

- Auth = session cookie / `X-API-Key` (`DASHBOARD_API_KEY`) or a verified Cloudflare Access JWT
  (`src/api/cf_access.py`, `CF_ACCESS_*`). `is_authenticated` is async.
- Routes live under a router included with `dependencies=[Depends(require_api_access)]`;
  `{user_id}` must equal `OWNER_USER_ID`.
- 5xx: `detail=hide_exc(exc, "<thông điệp tiếng Việt>")` (`api/errors.py`). Never `str(exc)`.
- User-facing labels (API labels, Discord embeds, AI prompt wording) use the securities terms in
  `docs/glossary.md` (English term, Vietnamese sentence).
- v1 request bodies inherit `V1RequestModel` (`extra="forbid"`) and use the `Ticker`, `DerivCode`,
  `TickerPath`, `TickerQuery` types and the caps in `api/dto/common.py`. v2 DTOs live in
  `api/dto/v2/` on `RequestModel` and return the `{data, meta}` envelope.
- Discord: `OwnerOnlyTree` / `OwnerOnlyView` / `is_owner` (deny by default when
  `OWNER_USER_ID` is empty). Reactions read structured footer refs (`bot/embed_refs.py`).
- AI only through `ai/agents/*` → `AIClient`; cache (`cache_ttl`) only for scheduled or explain
  agents, never pretrade. Wrap untrusted text in prompts as data.
- Never log tokens or keys; settings secrets are `SecretStr`.

## Calculations

- `tests/characterization/` pins baserate, indicators, P&L/VWAP, margin, basis, hedge,
  deriv-sim, plan lights, scoring and board exactly. `UPDATE_GOLDEN=1` = behaviour change and
  needs owner approval.
- CI job "Characterization (Postgres 16)" runs
  `pytest tests/characterization tests/readmodel/test_savepoint_sources.py` with
  `TEST_ON_POSTGRES=1`; the rest of the suite runs on SQLite only.
- Money and prices stay `Float`: the Decimal migration (Q4) is deferred until approved.
- Plan levels: `thesis.plan_service.validate_plan_levels` returns 422 unless Target > Entry
  (owner decision, kept).

## Migrations (`migrations/versions/`)

- One head, linear chain (`NNNN_<slug>`); the revision id is **≤ 32 characters**
  (`alembic_version.version_num` is `VARCHAR(32)`). CI runs upgrade, downgrade of the newest
  revision and `alembic check`.
- Indexes on live tables: `CREATE INDEX CONCURRENTLY` inside
  `op.get_context().autocommit_block()` on PostgreSQL (plain DDL on SQLite).
- Before a UNIQUE index or constraint, query for duplicates and **stop with the rows listed**;
  never delete data in a migration (see `0005_positions_open_unique.py`,
  `0013_fk_indexes_alert_dedup.py`).
- Every migration has a working `downgrade`. Mirror indexes and constraints in the ORM models.

## Before you push

```bash
ruff format --check src tests && ruff check src tests
PYTHONPATH=. lint-imports --no-cache
mypy src/ --ignore-missing-imports
pytest            # plus tests/characterization unchanged
```
