# Security review — stock-agent (2026-11-15)

Lens: `backend-design:security-discipline`, `backend-design:auth-and-authorization`.
Method: grep plus targeted reads (read-only). Not exhaustive. The XSS list (SEC-06) is a heuristic
sweep of string fields, not every one of the ~1 075 interpolations that do not go through `esc()`.

## Summary

- **No authentication on the API.** `get_current_user_id` (`src/api/deps.py:58`) just returns
  `settings.owner_user_id`.
- **The API binds 0.0.0.0** (`src/api/__main__.py:10`). Anyone who can reach the port can read and
  write trades and theses, and can call AI endpoints that cost money.
- **IDOR.** `resolve_user_id` (`deps.py:74-91`) trusts the `{user_id}` taken from the URL.
- **Discord commands are not gated to the owner.** Only `scheduler_trigger.py:35` checks, and it
  checks the *application owner* rather than `OWNER_USER_ID`.
- **`str(exc)` is returned in HTTP `detail`** in many routes. The frontend then renders that
  `err.message` with `innerHTML` and no escaping.
- **No secrets are logged.** However, `discord_token` and `perplexity_api_key` are plain `str`,
  not `SecretStr`.
- **Outbound calls are fine.** TLS verification is on and timeouts are set.

## Findings

| ID | Segment | file:line | Severity | Finding | Recommendation | Effort |
|---|---|---|---|---|---|---|
| SEC-01 | api | `api/deps.py:58-71`, `app.py:131-205` | Critical if reachable outside localhost | No authentication or authorization on any route, including buy/sell/adjust, thesis delete and AI calls. | Add a static API-key/bearer dependency on every `/api/v1` router (compare with `hmac.compare_digest`), or put the app behind an authenticating proxy. | S |
| SEC-02 | api | `api/__main__.py:10` | High | uvicorn binds `0.0.0.0` with no authentication. | Default to `127.0.0.1`; make host configurable. | S |
| SEC-03 | api | `api/deps.py:74-91`; `routes/readmodel.py:104-446`; `routes/today_loop.py:37` | High | IDOR: the `{user_id}` path parameter is trusted as-is. | Remove the multi-user URL forms, or enforce `path_uid == owner_user_id` and return 403 otherwise. | S |
| SEC-04 | api | `api/app.py:131-137` | Low–Med | CORS sets `allow_credentials=True` with methods and headers `*`. `/openapi.json` is still served in production; only `docs_url` is turned off. | Reject an origin of `*` in production; set `openapi_url=None` in production; list methods and headers explicitly. | S |
| SEC-05 | api | `routes/health.py:42-51` | Low | `/api/v1/me` returns `owner_user_id` (the Discord ID) to unauthenticated callers. | Require auth for this route, or stop returning the ID. | S |
| SEC-06 | frontend | see the list below | High (stored/reflected XSS) | API data reaches `innerHTML` without `esc()`. | Wrap with `esc()`, or use `textContent`. Add a lint rule and a CSP. | M |
| SEC-07 | api | `decisions.py:184,230,254`; `portfolio.py:286,355,438,505,647`; `thesis.py:110,114,165,170,711,803,831`; `market.py:92,140,212,257,291`; `briefing.py:103,122,138`; `memory.py:93`; `plans.py:126,132,275`; `pretrade.py:85`; `derivatives.py:102` | Med | Exception text, including AI and provider errors, is returned in HTTP `detail`. | Log the exception and return a generic message. Map domain errors to 4xx. | M |
| SEC-08 | api | `market.py:60,84`; `watchlist.py:50,77,103`; `plans.py:120`; `pretrade.py:85` | Low | The user-supplied ticker is reflected in error text. | Validate tickers at the boundary with `^[A-Z0-9]{1,10}$`. | S |
| SEC-09 | api | `api/dto/watchlist.py:10-18` | Med | `ticker` and `note` have no length or pattern limit. | Add `Field(min_length=1, max_length=10, pattern=…)` to `ticker` and `max_length=500` to `note`. | S |
| SEC-10 | api | `api/dto/*`; `routes/portfolio.py:58-112` | Low | DTOs do not set `extra="forbid"`; `qty` and `price` have no upper bound. No mass assignment (no `user_id` in request DTOs). | Add `extra="forbid"` and `le=` caps. | S |
| SEC-11 | bot | `bot/commands/*` | Med | Any member of the guild can run any command. That spends Perplexity budget and writes DB rows under that member's own `user_id`. | Add a global `interaction_check` against `OWNER_USER_ID`, plus `default_permissions` and `guild_only`. | S |
| SEC-12 | bot | `bot/signal_reaction_listener.py:136-168,198-216` | Med | Reactions are not checked against the owner, so anyone who reacts can trigger a buy/sell signal, mute an alert or snooze a watchlist item. | Return early if `event.user_id != OWNER_USER_ID`. | S |
| SEC-13 | bot | `bot/commands/scheduler_trigger.py:32-36` | Low | The owner check uses the Discord application owner, not `OWNER_USER_ID`. | Use `OWNER_USER_ID` consistently. | S |
| SEC-14 | platform | `platform/config.py:25,33`; `ai/client.py:76-85` | Low | The token and API key are plain `str`, so dumping or logging settings would leak them. | Use `SecretStr` and add a redaction processor to structlog. | S |
| SEC-15 | ai | `ai/prompts/brief.py`, `ai/agents/briefing.py`, `suggest_agent.py`, `ai/client.py:260-261,376` | Med (indirect prompt injection) | News text and free text (thesis, notes) go into prompts without delimiters. Model output goes to Discord (`allowed_mentions` is not configured) and to HTML (see SEC-06). | Put untrusted text in delimited blocks; set `AllowedMentions.none()`; escape on render; require human confirmation before AI-driven state changes. | M |
| SEC-16 | market | `adapters/vci.py`, `kbs.py`, `vndirect.py`, `registry_loader.py:162`, `fundamentals.py:120` | Info (OK) | httpx verifies TLS by default; timeouts are explicit. | — | — |
| SEC-17 | api | `app.py` (middleware) | Low | No CSP, `X-Content-Type-Options` or `Referrer-Policy`. Without a CSP, SEC-06 is fully exploitable. | Add a middleware: `CSP script-src 'self'`, `nosniff`, `Referrer-Policy`. | S |

## SEC-06 details

All paths are under `src/api/static/dashboard/js/`. The `esc()` helper is at `utils/format.js:63`.

**Error message or server `detail` rendered into `innerHTML`:**

- `modules/watchlist/watchlist-loader.js:71`
- `modules/thesis/thesis-suggest.js:130,160,190`
- `modules/thesis/thesis-service.js:293`
- `modules/decision/decision-loader.js:150,168,335`
- `modules/portfolio/portfolio-loader.js:98`

**Unescaped free text or AI/API strings:**

- `modules/portfolio/adjust-position.js:347` — `t.note`
- `modules/dashboard/dashboard-loader.js:147-149, 243, 310-311`
- `modules/attention/attention-loader.js:97,101`
- `modules/today-loop/today-loop-renderer.js:53,54`
- `modules/decision/decision-loader.js:359` — the `<option>` element
- `modules/thesis/conviction-timeline/renderer.js:220,231,284,290` — the ticker is used in an `id` and in a selector
- `modules/dashboard/render-heatmap.js:56` and `modules/thesis/render-price-chart.js:123` — ticker in `aria-label`
- `utils/icons.js:80` — `opts.label` in an attribute
- `utils/format.js:55` — `badge()` does not escape `val`

**Lower risk:** labels looked up from constant maps on the client, and numbers that go through
`fmt`/`fmtPct`. These are only safe when the lookup falls back to a constant.

**What already works well:**

- `esc()` is correct and escapes `& < > ' "`.
- Several renderers already use `esc()` (decision outcome, baserate `v.text`, conviction verdict).
- The global exception handler is generic.
- The portfolio and thesis DTOs have length and pattern limits.
- `/docs` is turned off in production.
