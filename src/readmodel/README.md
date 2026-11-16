# readmodel

Owner: read-optimized projections for UI and queries.

**Boundary:** dashboard service, leaderboard service, thesis timeline read queries, optimized read queries and projections for API/bot consumption.

**Contract:** All queries here are read-only. No writes. No business logic. Exposes `DashboardService`, `LeaderboardService`, `ThesisTimelineQuery`. Write-side mutations must go through domain segment services.

**Do NOT put here:** write-side business logic, AI calls, market data fetching.

**Screen queries for `/app` (/api/v2):** `shell_query` — market strip (index quotes, ratios
not percents) and ticker search (accent-insensitive, the user's known tickers first).
`board_screen` — "Danh mục": position board + natural frequency (wins/episodes) + stored plan
lights; ratios as fractions; row errors as flags (never exception text).
`ticker_screen` — "Chi tiết mã": quote, precedents (natural frequency per horizon, episode
returns, path to Stop/Target), 120 closes, stored plan, position, last 10 decisions.
`today_screen` — "Hôm nay": stored brief (no AI call), attention items, plan lights, today's
decisions; phase morning/session/eod from ICT time.
`market_screen` — "Thị trường": indices, last scan mood, today's change of followed tickers by
sector, pending catalysts.
`derivatives_screen` — "Phái sinh": VN30F contracts, basis vs history, VN30 precedents, futures
book with marks, hedge plan (`hedge_view`, also used by `/api/v1/derivatives/hedge`).
`plans_screen` — "Kế hoạch": open plans (stored check), decision journal + lessons, natural
frequency of evaluated decisions, AccuracyProjection summary.
