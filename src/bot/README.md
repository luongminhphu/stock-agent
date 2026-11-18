# bot

Owner: Discord bot runtime and command routing only.

**Boundary:** Discord bot process, command handlers (thin cogs), scheduler registration (times
only), Discord delivery subscribers, and the outbox worker.

**Contract:** Each command handler resolves user intent and delegates to the appropriate domain
service or readmodel query. No business logic lives here. `bot` imports no `*.models`
(`adapters-no-orm`) and no `*.repository` (`adapters-no-repository`).

**Do NOT put here:** thesis rules, watchlist logic, market data processing, AI prompting.

## Layout

| Path | Role |
|---|---|
| `app.py` | Builds the bot (`OwnerOnlyTree`, `allowed_mentions` none), registers cogs (`_register_cogs`), starts subscribers and schedulers, registers outbox handlers. `close()` stops the scheduler, drains the event bus and closes the AI client (S-05). |
| `access.py` | `is_owner`, `OwnerOnlyTree`, `OwnerOnlyView`. **Deny by default**: with `OWNER_USER_ID` empty nobody passes and startup logs `bot.access.owner_not_configured`. |
| `commands/` | Cogs and embed builders |
| `commands/stats.py`, `commands/stats_embeds.py` | `/baserate /drawdown /valuation /volregime /liquidity /event /seasonality /breadth` over `market.stats_service.StatsService` (`bootstrap.get_stats_service`). Embed: plain summary first (re-checked by `stats.language`), detail lines, caveats, `Unavailable` as “Chưa có dữ liệu: …”; Discord limits enforced in the pure builder |
| `scheduler.py` | `JobSpec`s, `tasks.loop` times, `@guarded` wrappers, Discord delivery. Job bodies live in `<segment>/jobs.py`. The module docstring lists every JobSpec as `[name]` (checked by `tests/bot/test_scheduler_ordering.py`). |
| `scheduler.OutboxWorker` | Every 20 s, every day: `platform.outbox.run_outbox_once` with the handlers registered in this process |
| `invalidation_subscriber.py` | Outbox handler for `discord.thesis_invalidated` (needs `DISCORD_ALERT_CHANNEL_ID`) |
| `proactive_watch_subscriber.py`, `position_risk_subscriber.py`, `post_mortem_subscriber.py` | Event-bus subscribers that send Discord embeds (still on the in-memory bus, not the outbox) |
| `signal_reaction_listener.py`, `embed_refs.py` | Owner reactions (✅ / 🔴 / ⏭️) read structured footer refs `ticker:… · alert:…`; the execution signal is idempotent per `source_ref` (A-23) |
| `brief_delivery.py` | Sends a generated brief to its channel (terms footer + explain button on the last page) |
| `glossary_ui.py` | Glossary on Discord (PR 3D): `annotate_embeds` adds `Thuật ngữ: …` under the disclaimer footer of stats / Pre-trade / Brief embeds (≤ 6 terms, footer ≤ 2048, embed ≤ 6000); `ExplainView` / `ExplainButton` “📖 Giải thích” (owner-only, ephemeral, level-aware); `GlossaryGateway` = `glossary.service.GlossaryService` with one session per call, seed fallback for the index |
| `commands/glossary.py` | `/hoi <thuat_ngu>` (autocomplete, ephemeral card) and `/settings level [cap_do]` (Cơ bản / Chuyên sâu, same store as `/api/v2/settings/level`) |

Scheduled jobs (ICT): see the docstring of `scheduler.py`. The thesis snapshot job
(`thesis.snapshot`, 15:10) has its JobSpec in `market/snapshot_scheduler.py`; the scheduler is
built in `platform.bootstrap` and started by `app._start_snapshot_scheduler`. The corporate-action
sync (`market.corporate_actions_sync`, 17:30) keeps its JobSpec and `@guarded` in `market/jobs.py`;
`scheduler.CorporateActionSyncScheduler` only owns the clock and the catch-up call.

## Known gaps

- `/thesis aggregate` (`commands/thesis_crud.py`) still fetches prices and positions itself
  before calling `DashboardService` (audit A-21).
- `briefing/briefing_listener.py` still wires `BriefingService` by hand instead of
  `platform.bootstrap.build_briefing_service` (A-22); `commands/briefing.py` uses the factory.
- The "unlock date in the future" rule of `/position_lock` lives only in the cog (A-20).
- Reminders are sent first and committed once at the end (`watchlist/jobs.py`, S-12).
