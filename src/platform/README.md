# platform

Owner: infra-level concerns only.

**Boundary:** config, DB connection/session, structured logging, health checks, the composition
root (`bootstrap.py` + `container.py`), event bus, outbox, job runner.

**Contract:** `platform` imports no business segment (contract `platform-independent`); the one
exception is `bootstrap.py`, the composition root that wires every segment. Anything that needs
a segment (e.g. the VN trading calendar) is injected.

**Do NOT put here:** business rules, domain models, AI prompts, market data adapters.

## Modules

| Module | Role |
|---|---|
| `config.py` | `Settings` / `settings`. Secrets (`discord_token`, `perplexity_api_key`, `dashboard_api_key`) are `SecretStr`. `CORS_ORIGINS_RAW` rejects `*`. `QUOTE_SHARED_MAX_AGE_SECS` default 0 (off). |
| `db.py` | `Base`, `AsyncSessionLocal`, `get_session`, `upsert_rows` / `upsert_in_session` |
| `logging.py` | structlog JSON logs, `get_logger`, `redact_secrets` processor (a safety net, not a licence to log secrets) |
| `bootstrap.py`, `container.py` | Builds and holds singletons; `get_*()` accessors. Wires the ports: `get_thesis_lookup` / `get_signal_lookup` (`portfolio.ports`), `get_ai_context_sources` (`ai.context_ports`). Shared factory `build_briefing_service(session)` (api and bot): watchlist + stats service + `BriefingAgent` only since PR 2F; `quote_service` / `full_context` are accepted and ignored. |
| `event_bus.py` | In-memory bus, one worker per process. Per-handler timeout (180 s default), bounded dead letters (200), dedup recorded only after successful delivery (S-03). `publish_after_commit(session, event)` and `spawn_after_commit(session, factory)` run only after the session commits. |
| `events.py` | Domain event dataclasses |
| `outbox.py` | Transactional outbox (table `outbox`, migration `0014_outbox`): `enqueue_outbox` in the business transaction, `register_outbox_handler`, `run_outbox_once` (SKIP LOCKED, exponential backoff 30 s → 1 h, 8 attempts). The worker runs in the bot process (`bot.scheduler.OutboxWorker`). |
| `scheduling.py` | `JobSpec`, `@guarded`, `run_job`, `catch_up`, `job_runs` ledger (migration `0004_job_runs`): trading-calendar gate, once-per-day claim, catch-up window, `job.start` / `job.end` logs with `run_id`, never raises |
| `scheduler_monitor.py`, `feedback_loop_monitor.py` | In-memory failure tracking and Discord alerts for jobs / the user-action loop |
| `health.py` | `/health` (liveness, no I/O) and `/ready` (DB + bootstrap singletons) |
| `ttl_cache.py` | `AsyncTTLCache` with stampede protection |

Event and outbox tables: `docs/architecture/events.md`.

## Known gaps

- The bus worker runs handlers of one event serially; AI handlers can delay alerts behind them
  (audit S-10).
- No job deletes delivered outbox rows yet.
- Readmodel cache and the bus are per process: bot writes do not evict the API cache (S-16).
