# ai

Owner: AI orchestration layer.

**Boundary:** Perplexity client (with retry/circuit breaker), prompt packs, structured output schemas, general investor agent, thesis review agent.

**Contract:** Exposes typed async callables that return Pydantic structured outputs (e.g. `ThesisReviewOutput`). Domain segments call AI agents; AI agents do NOT own domain rules.

**Do NOT put here:** thesis business rules, watchlist logic, market data fetching.

**Domain context in (contract `ai-no-domain`):** `ai` never imports thesis/portfolio/watchlist/briefing. `context_ports.py` declares Protocol ports (`ThesisContextSource`, `PortfolioContextSource`, bundled as `DomainContextSources`); the owning segments implement them (`thesis/ai_context.py`, `portfolio/ai_context.py`) and `platform/bootstrap.py` wires them. `ContextBuilder` and `InvestorProfileService` take `sources=` (default: bootstrap wiring).
