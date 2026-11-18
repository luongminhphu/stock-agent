# briefing

Owner: morning / end-of-day brief generation.

**Boundary:** morning brief, end-of-day brief, watchlist-aware brief generation,
formatting/templating for natural language briefing output, brief snapshots and feedback.

**Contract:** Exposes `BriefingService` with `generate_morning_brief(user_id)`,
`generate_eod_brief(user_id)` and `record_feedback(...)`. Consumes the watchlist and
`market.StatsService.extremes`; delegates the plain-language reading to
`ai.agents.BriefingAgent.explain_extremes`. Delivery to Discord goes through the
`BriefDelivery` protocol implemented by `bot/brief_delivery.py`.

**Do NOT put here:** raw quote fetching logic, thesis scoring, bot delivery mechanism.

## Content (PR 2F, owner direction 18/11/2026)

- No forecasts, no signals, no market lean. A brief lists ONLY metrics of the watchlist tickers
  and VN-Index whose latest value is <= P5 or >= P95 of their own history (point in time), one
  line each with the value, a frequency ("chỉ x/n phiên ..."), n and the data period
  (`briefing/extremes.py`).
- Nothing extreme -> the single sentence "Không có chỉ số nào ở mức cực đoan so với lịch sử."
  and no AI call. Stats unavailable -> one sentence saying the check did not run.
- The AI headline/summary must pass `stats.language` (the agent retries once with a stricter
  rule, the service checks again); otherwise it is dropped (`ai.briefing.language_rejected`)
  and the deterministic headline + lines are shown (`summary_source="rules"`).
- `BriefOutput` keeps the verdict-era fields (`sentiment`, `prioritized_actions`,
  `ticker_summaries`, ...) for old snapshots; new briefs leave them at defaults and the
  formatter never renders them.

## Wiring

- `platform.bootstrap.build_briefing_service(session, full_context=...)` is the shared
  composition root. The P&L / thesis / lessons / investor-profile collaborators it passes are
  accepted and ignored since PR 2F (removing them is a platform follow-up).
- `stats_service` is a constructor argument; when omitted the service resolves it lazily with
  `platform.bootstrap.get_stats_service` (same pattern as `thesis.PreTradeService`).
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
