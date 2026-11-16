# watchlist

Owner: watchlist state and alert management.

**Boundary:** watchlist CRUD, scan service (price/signal triggers), signal engine, alert service,
reminder service, proactive watch, reactions to thesis reviews, related repositories and models.

**Contract:** `src.watchlist` exports `WatchlistService`, `ScanService`, the signal engine
(`SignalEngine`, `SignalReport`, `SignalType`), models, DTOs and errors; `AlertService` and
`ReminderService` are imported from their modules. Repositories are not re-exported and api/bot
never import them (contract `adapters-no-repository`). May reference `Thesis.id` from the thesis
segment but imports no thesis business logic.

**Do NOT put here:** thesis review rules, market data adapters, bot command parsing, Discord
delivery.

## Jobs (`jobs.py`; the bot registers the times)

- `watchlist.scan` every 15 min in session: `scan_watchlist`, plus `reactivate_cooled_down_alerts`.
  Tickers whose thesis health score is < 50 fire on smaller moves (`thesis_score_query`).
- `reminder.daily` / `reminder.weekly` 08:00: `deliver_due_reminders(user_id, frequency,
  open_sender)`; the bot passes the Discord sender. Reminders are sent and then committed once
  at the end (audit S-12, open).
- `proactive_watch.*` 09:15 / 11:15 / 14:15: `request_proactive_watch` publishes
  `ProactiveWatchRequestedEvent`; `ProactiveWatchListener` scans, commits the alerts, then
  publishes `ProactiveWatchAlertFiredEvent` × N for `bot.ProactiveWatchSubscriber`.

## Events and data

- `SignalDetectedEvent` was removed (nobody listened). Signals are still persisted in
  `signal_events`, and scan results reach Discord through the bot's scan job.
- `ScanService` publishes `WatchlistScanCompletedEvent` (cache eviction only).
- `review_outcome_reactor.ReviewOutcomeReactor` adjusts priority/notes/alerts after an AI review
  and publishes `ThesisClosedEvent` with `publish_after_commit` when it closes a thesis.
- `portfolio_signal_lookup.PortfolioSignalLookup` implements `portfolio.ports.SignalLookup`
  (wired in `platform/bootstrap.py`).
- Migration `0013`: index on `reminders.watchlist_item_id` (UNIQUE, 1:1 with the item) and a
  partial UNIQUE `(user_id, dedup_key)` on open alerts (D-06, D-33). Scan, P&L and alert
  reactivation no longer loop one query per ticker (D-31).

## Known gaps

- `strong_move` signals have no persisted per-day dedup and alert status changes have no
  compare-and-set (audit S-11).
- `alerts.thesis_id` is still `String(64)` with no FK (D-05).
