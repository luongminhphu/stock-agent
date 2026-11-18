# thesis

Owner: thesis lifecycle and all thesis-related business rules (thesis = "kế hoạch nắm giữ" in
the UI).

**Boundary:** thesis CRUD lifecycle, assumptions, catalysts, plans and plan lights, review
service, scoring service, invalidation service, decision journal / outcome / replay, lessons,
snapshot/performance tracking, pretrade, thesis repositories and models.

**Contract:** `src.thesis` exports `ThesisService`, `ScoringService`, `InvalidationService`
(plus models/enums such as `ThesisStatus`); `ReviewService`, `DecisionService` and the other
services are imported from their modules.
Watchlist and briefing segments may reference thesis IDs but must NOT import thesis business
rules directly. Repositories are not re-exported from `src.thesis` and api/bot never import them
(contract `adapters-no-repository`).

**Do NOT put here:** market data fetching, `ai.client` calls (use `ai.agents.*`;
contract `domain-no-ai-client`), Discord delivery, scheduler registration.

## Services moved here from adapters

- `ThesisService.get_with_health(thesis_id, user_id)`: score, breakdown, tier and the
  "persisted score else computed total" rule (A-16). `find_by_id`, `list_active_tickers`.
- `suggest_service.SuggestService(agent, registry).suggest(ticker)`: AI thesis draft with
  registry context (A-15).
- `plan_service`: `PlanCheckService` (plan lights, `evaluate_one`, `run`), suggestion of levels
  from precedents, `validate_plan_levels` (Stop < Entry; Target > Entry), and `explain_plan`, which
  builds a typed `BaseRateFacts` and calls `ai.agents.PlanExplainer`. Plan prices use
  `Quote.settled_price`.
- `pretrade_service.PreTradeService.check_card` (PR 2E): the /pretrade **Base rate card**
  (`pretrade_card.BaseRateCard`): StatsService numbers (base rate of the current MA50/MA200
  state, drawdown, liquidity with sessions to exit the intended quantity, vol regime),
  deterministic risk checks (only these can block), thesis invalidation and an explanation
  (`ai.agents.PreTradeAgent.explain`, checked by `stats.language`, else the engine summaries).
  No verdict, no buy/sell signal. `check` returns the legacy `PreTradeCheckOutput`
  (`to_legacy_output`, card in `base_rate_card`) until api/bot render the card.
- `invalidation_rules.InvalidationRuleService`: quantitative invalidation
  (`stats.invalidation.InvalidationRule`) evaluated via `StatsService.invalidation`; belief
  templates with a `Condition` counterpart (`BELIEF_RULES`) are mapped, everything else is
  reported "chưa định lượng". User rules are stored in `theses.invalidation_rules` (JSON,
  migration `0016`) through `ThesisService.set_invalidation_rules` / `clear_invalidation_rules`
  (`validate_rules`: free text raises `InvalidRuleError`); stored rules replace the template
  mapping when present.
- Outcome scoring: Base rate card rows (`PRETRADE_ADVICE`, `active_signal = BASE_RATE_CARD`)
  make no prediction. The outcome filler skips them (outcome fields stay NULL),
  `evaluate_outcome` refuses them and replay never claims them.

## Side effects

- `ThesisClosedEvent` is published with `publish_after_commit` (`service.close` / `invalidate`).
- `thesis_review_listener.ThesisReviewListener` commits the review and, when the thesis is judged
  broken, writes the outbox row `discord.thesis_invalidated` (`notifications.py`) **in the same
  transaction**; the bot delivers it. `ThesisInvalidatedEvent` no longer exists.
- `post_mortem_service.PostMortemService` (on `ThesisClosedEvent`) uses `ai.agents.PostMortemAgent`
  and publishes `ThesisPostMortemReadyEvent`.
- Deleting a thesis keeps its decision journal: `decision_logs.thesis_id` is `ON DELETE SET NULL`
  (migration `0011`, D-07).
- `DecisionService.record_execution_signal` is idempotent per `source_ref` (migration `0009`,
  A-23). Replay claims rows through `lesson_status` with `FOR UPDATE SKIP LOCKED`, so the AI is
  called once per decision (migration `0008`, S-13).

## Ports implemented here

- `portfolio_lookup.PortfolioThesisLookup` → `portfolio.ports.ThesisLookup`.
- `ai_context.ThesisAIContextSource` → `ai.context_ports.ThesisContextSource`.

Both are wired in `platform/bootstrap.py`.

## Jobs

- `jobs.py`: `thesis.maintenance` (08:25 ICT, before the 08:30 brief), `decision.outcome_fill`
  (chained after the 15:05 close capture succeeds), `decision.replay` (15:15), `plan.check`
  (15:30). The bot registers the times in `bot/scheduler.py`.
- `snapshot_job.run_snapshot_job`: `thesis.snapshot` (15:10, trading days), one row per thesis
  per ICT day (upsert, migration `0010`, S-14); scheduled through `market/snapshot_scheduler.py`.

## Known gaps

- `pretrade_service.py` imports the portfolio repository directly (audit A-36; the watchlist
  and briefing reads were dropped in PR 2E).
- `DecisionService.evaluate_outcome(decision_id)` has no ownership check (A-14).
- `repository.list_reviews_batch` slices per thesis in Python (D-17).
