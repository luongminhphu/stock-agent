# ADR 0001 — Shared quote store instead of a shared rate limiter (S-21)

- Status: accepted (first step implemented, off by default)
- Date: 2026-11-16
- Plan item: `docs/refactor-plan-2026-11-15.md` §2.1 S-21 (market, Medium)

## Context

Broker rate limits are enforced per process. `market/adapters/http_guard.py` keeps a
token bucket per host (`trading.vietcap.com.vn` 3 req/s, burst 5, and so on) in module
memory. The API process (`uvicorn src.api.app:app`) and the bot process
(`python -m src.bot`) each build their own `QuoteService` and their own guards, so
together they can send twice the intended rate to the same broker. They also fetch
the same tickers independently. The bot's scan (every 15 min) and deriv-sim (every
5 min) fetch the watchlist, while every dashboard load fetches thesis and position
tickers.

Both processes already write every successful live fetch to `market_quote_cache`
(one row per ticker, upserted, with `saved_at`). Until now the only reader was the
warm-load at startup.

## Options

1. **Shared quote store (chosen).** Before a live fetch, `QuoteService` reads
   `market_quote_cache` rows saved within `QUOTE_SHARED_MAX_AGE_SECS`. Fresh tickers are
   served from the DB. Only the missing or stale ones go to the broker, and that fetch
   is persisted as before. Whichever process fetched first saves the call for the other.
   - Pros:
     - No new table or migration, and no new dependency.
     - One indexed PK lookup (`ticker IN (…) AND saved_at >= :cutoff`) per in-process
       cache miss.
     - Degrades to today's behaviour on any DB error.
     - Easy to reason about, because a quote is never older than the configured age.
   - Cons:
     - The rate limit itself is still per process. Two cold processes asking for
       disjoint tickers at the same moment still both call the broker.
     - Quotes can be up to N seconds old, against the 3 s in-process TTL today.
2. **DB-backed shared token bucket.** A row per host in Postgres
   (`SELECT … FOR UPDATE` or an atomic `UPDATE … RETURNING`), consulted before every HTTP
   call.
   - Pros: it is a real global limit.
   - Cons:
     - It needs an additive migration.
     - It puts a DB round trip and a row lock on every broker request, including the
       hot EOD capture path.
     - The row becomes a contention point.
     - On SQLite (tests) the semantics differ.
     - A DB outage blocks market data.
3. **Only the bot or a worker talks to brokers, and the API reads only the DB.** This is
   the long-term shape in the plan. It needs the bot to own a periodic quote refresh for
   *every* ticker the dashboard shows (thesis, positions, universe heatmap) during the
   session, plus a staleness UI. That is too invasive for one step.

## Decision

Take option 1 now, as the smallest safe step toward option 3.

- Code:
  - `QuoteService(shared_max_age_secs=…)` in `src/market/quote_service.py`.
  - Wired from `Settings.quote_shared_max_age_secs` in `src/platform/bootstrap.py`.
- It applies only to the live-fetch branch, inside trading hours. Off-hours behaviour
  (`last_known`) and the EOD close capture are unchanged.
- Rows served from the store are **not** re-persisted, so `saved_at` keeps the real
  fetch time and a row cannot stay "fresh" forever by being read.
- **Default `0` = off**, so nothing changes until the owner opts in. Recommended
  production value: `QUOTE_SHARED_MAX_AGE_SECS=20` on both processes. A watchlist scan
  or a dashboard load then covers the other process for 20 s.

## Consequences

- No migration. `market_quote_cache` already has the columns needed.
- Freshness becomes "≤ N seconds since some process fetched it". The board and P&L
  already show stale flags off-hours. In-session staleness is bounded by N.
- Revisit option 2 only if `http_guard.host_blocked` (429) logs still show both
  processes hitting the same host after this is enabled. Move toward option 3 by adding
  a bot job that refreshes the dashboard's ticker set every N seconds during the
  session, so that the API rarely needs to fetch live.
