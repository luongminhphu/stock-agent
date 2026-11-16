# api

Owner: HTTP API surface.

**Boundary:** FastAPI app, route definitions, DTOs/response models, OpenAPI schema.

**Contract:** Routes expose capabilities from `readmodel` and domain services only. No business logic in route handlers. Thin as possible — validate input, call service, return DTO.

**Do NOT put here:** domain logic, AI prompts, direct DB queries outside readmodel.

## /api/v2 (new UI at `/app`)

Envelope `{data, meta}` and error contract live in `dto/v2/__init__.py`; DTOs in `dto/v2/*.py`
(`extra="forbid"`). Routers are mounted under `/api/v2` with `require_api_access`.

| Route | Module | Readmodel |
|---|---|---|
| `GET /shell/market-strip` | `routes/v2_shell.py` | `shell_query.market_strip` (provider failure → `meta.partial=["quotes"]`) |
| `GET /symbols?q=&limit=` | `routes/v2_shell.py` | `shell_query.search_for_user` |
| `GET /screens/today?phase=` | `routes/v2_screens.py` | `today_screen.TodayScreenQuery` (brief/attention/plans/decisions; phase from ICT time) |
| `GET /screens/market` | `routes/v2_screens.py` | `market_screen.MarketScreenQuery` (indices, mood, sector heatmap, catalysts; RRG lazy via `/api/v1/rrg/thesis`) |
| `GET /screens/derivatives` | `routes/v2_screens.py` | `derivatives_screen.DerivativesScreenQuery` (contracts, basis, VN30 precedents, book, hedge; `hedge_view` shared with v1 `/derivatives/hedge`) |
| `GET /screens/plans` | `routes/v2_screens.py` | `plans_screen.PlansScreenQuery` (plans, journal + lessons, decision tally, accuracy ledger) |
| `GET /screens/ticker/{ticker}` | `routes/v2_screens.py` | `ticker_screen.TickerScreenQuery` (6 panels; unknown ticker → 404 `TICKER_NOT_FOUND`) |
| `GET /screens/board` | `routes/v2_screens.py` | `board_screen.BoardScreenQuery` (panels `board` + `plans`, one session each; `partial`: plans, quotes) |
