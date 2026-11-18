# ai

Owner: AI orchestration layer.

**Boundary:** the shared Perplexity client, prompt packs, structured output schemas, agents
and the investor memory (`ai/memory`).

**Contract:** Exposes typed async agents that return Pydantic / dataclass outputs. Domain
segments call agents; agents do NOT own domain rules.

**Do NOT put here:** thesis / watchlist / portfolio business rules, market data fetching.

## Layout

| Path | Role |
|---|---|
| `client.py` | `AIClient`: timeout, retry on 429/5xx honouring `Retry-After` (no retry on timeout), circuit breaker, daily call/token budget per ICT day, `ai.call` log, optional cache (`cache_ttl`). Only `ai/agents/*` may import it (contract `domain-no-ai-client`). |
| `agents/` | `BriefingAgent`, `PreTradeAgent`, `ThesisReviewAgent`, `ThesisSuggestAgent`, `ReplayAgent`, `PostMortemAgent`, `PlanExplainer`, `PortfolioRiskNarratorAgent`, `RRGRotationAgent` |
| `prompts/` | Prompt packs; `_spec.py` holds `PromptSpec` and `data_block` / `data_inline`, which wrap untrusted text (notes, news, user input) in `<data>` blocks the model is told to treat as data (SEC-15), and `TERMINOLOGY_RULE` (English securities terms from `docs/glossary.md`, Vietnamese sentences). `AIClient` appends both (`SHARED_SYSTEM_RULES`) to every system prompt once |
| `schemas/` | Structured output schemas |
| `context_builder.py`, `context_ports.py` | Domain context for prompts (below) |
| `memory/` | `MemoryService` (interaction log, latest snapshot view), `InvestorProfileService`, `LessonService`, `FeedbackLedger` (subscribes to `BriefFeedbackRecordedEvent`, `PretradeAdviceReconciledEvent`), consolidator |
| `memory/jobs.py` | Scheduled jobs `investor_profile.snapshot` (08:20 ICT) and `memory.consolidate` (Sundays 09:00); the bot only registers the times |
| `memory_injection_listener.py` | Writes post-mortem lessons into memory on `ThesisPostMortemReadyEvent` |

Cache (`cache_ttl`) is only for scheduled or explain agents, never for pretrade.

`PreTradeAgent.explain(facts)` (PR 2E) only reads the Base rate card numbers it is given as plain
data and returns `PretradeExplanation` (summary ≤ 2 sentences + points; no verdict, confidence or
proceed). Text failing `stats.language` (forecast / buy-sell wording) is retried once with a
stricter instruction, then dropped (`None`, log `ai.pretrade.language_rejected`).
`PreTradeCheckOutput` is now only the legacy /pretrade response shape built by thesis.

## Domain context in (contract `ai-no-domain`)

`ai` never imports thesis/portfolio/watchlist/briefing. `context_ports.py` declares Protocol
ports (`ThesisContextSource`, `PortfolioContextSource`, bundled as `DomainContextSources`); the
owning segments implement them (`thesis/ai_context.py`, `portfolio/ai_context.py`) and
`platform/bootstrap.py` wires them (`get_ai_context_sources`). `ContextBuilder` and
`InvestorProfileService` take `sources=` (default: bootstrap wiring).

`PlanExplainer` takes typed precedent facts (`BaseRateFacts`) built by `thesis.explain_plan`;
it never reads thesis or market data itself.

## Known gaps

- `agents/rrg_rotation.py` still holds the rule-based BUY/REDUCE/AVOID fallback
  (`_classify_quadrant`, `_rule_based_fallback`); it belongs in `market` (audit A-34).
- `agents/replay.py` and `memory/memory_service.py` start untracked background tasks
  (`create_task` / `ensure_future`, audit S-18).
