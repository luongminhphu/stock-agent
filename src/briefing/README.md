# briefing

Owner: narrative market brief generation.

**Boundary:** morning brief, end-of-day brief, watchlist-aware brief generation,
formatting/templating for natural language briefing output, brief snapshots and feedback.

**Contract:** Exposes `BriefingService` with `generate_morning_brief(user_id)`,
`generate_eod_brief(user_id)` and `record_feedback(...)`. Consumes market data and watchlist
state; delegates AI narrative to `ai.agents.BriefingAgent`. Delivery to Discord goes through the
`BriefDelivery` protocol implemented by `bot/brief_delivery.py`.

**Do NOT put here:** raw quote fetching logic, thesis scoring, bot delivery mechanism.

## Wiring

- `platform.bootstrap.build_briefing_service(session, full_context=...)` is the shared
  composition root. `full_context=True` adds P&L, thesis, lessons and investor-profile sources;
  the API (`api/deps.get_briefing_service`) uses the full context since the owner approved
  Q6 / audit A-22, so a brief generated from /app has the same sources as `/morning_brief`.
- `bot/commands/briefing.py` and `briefing_listener.py` still construct `BriefingService` by
  hand.

## Jobs and events

- `jobs.py`: `run_scheduled_brief(phase)` calls `BriefingListener.run` directly, so the job
  runner records the real outcome (failed or undelivered brief → `job_runs` failed, caught up).
  Bot JobSpecs: `briefing.morning` 08:30 ICT (catch-up until 10:00), `briefing.eod` 15:00
  (until 18:00).
- `BriefingRequestedEvent` (manual trigger) → `BriefingListener._handle`.
- After a brief is committed and delivered the listener publishes `BriefingReadyEvent`
  (cache eviction).
- `record_feedback` publishes `BriefFeedbackRecordedEvent` with `publish_after_commit`.
- Brief tickers are still stored as CSV in `brief_snapshots.tickers` (audit D-08).
