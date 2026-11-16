---
name: stock-ui
description: Use when building or changing a screen, dialog, component, chart or style of the stock-agent web UI under src/api/static/app (the /app shell, vanilla ES modules, no framework, no JS build). Covers the folder layout, the one-store-one-call screen pattern, safe rendering with html`` + render, form dialogs, VN price colours, Vietnamese copy, cache busting, the CSS bundle, node tests, the Playwright visual check and the MASTER.md §7 delivery checklist.
---

# stock-ui — screens in `/app`

Read first: `design-system/stock-agent/MASTER.md` (source of truth; direction **C · Bằng chứng
trước**) and `CLAUDE.md` § Design. Skill order for UI work: `modern-web-guidance` first, then
`ui-ux-pro-max`, then `dataviz` for charts.

## Layout (`src/api/static/app/`)

| Path | Holds |
|---|---|
| `css/tokens.css → base.css → components.css → screens.css` | Concatenated into `app.bundle.css` by `build_bundle.py`. Never edit the bundle by hand. |
| `js/core/` | `api.js` (`get`/`post`, `ApiError`, 401 handler), `escape.js` (`html`, `render`, `raw`), `store.js`, `router.js`, `format.js` (`fmtPrice`, `fmtPct`, `fmtFreq`, `priceTone`, ICT dates), `keys.js` |
| `js/components/` | `form-field.js`, `feedback.js` (`toast`, `announce`, `openDialog`), `state-view.js` (`renderState`), `evidence.js` (tally, chips, range bar), `num-table.js`, `chart-figure.js`, `market-strip.js`, `search-box.js` |
| `js/charts/` | `core.js` (SVG helpers, `token()` reads CSS vars) + `price.js`, `episodes.js`, `rrg.js`, `spark.js` |
| `js/screens/<screen>/` | `index.js` (mount, store, events), `view.js` (pure view functions, unit-tested), `*-dialog.js` for writes |
| `js/main.js` | Route table (`#/hom-nay`, `#/danh-muc`, `#/ma/:ticker`, `#/ke-hoach…`, `#/thi-truong`, `#/phai-sinh…`), lazy `import()` per screen |
| `tests/*.test.js` | `node --test`, no dependencies |
| `icons/` | Phosphor icons copied in; use nothing else |

## Screen pattern

- **One store, one read call.** `createStore((_, signal) => get('/api/v2/screens/<name>', { signal }), { isEmpty })`.
  The store aborts the previous request on reload. Copy `js/screens/board/index.js`.
- The payload is the `{data, meta}` envelope (`api/dto/v2/__init__.py`). Show `meta.as_of` and handle
  `meta.partial` (e.g. `["quotes"]`) as a quiet notice, not an error.
- Render every state through `renderState(el, state, { empty, emptyAction, onRetry, rows })`: loading
  skeleton, empty (Vietnamese text + action), error (retry). Only call your view when it returns false.
- Keep view functions pure (`view.js`: data → `html```) so `node --test` can cover them.
- Exactly one `<h1 class="page-title" tabindex="-1">` per screen; after a reload, move focus back
  to the control that triggered it (see `reloadFocus` in `board/index.js`).
- A new screen needs its backend first, in a **separate** PR: readmodel query
  (`src/readmodel/<name>_screen.py`) + DTO (`src/api/dto/v2/`) + route in
  `src/api/routes/v2_screens.py`. Use the `stock-backend` skill for that part.
- Writes (buy/sell, plans, derivatives, watchlist) use the existing `/api/v1/*` routes through
  `post(...)`, then `store.load()`.

## Rendering — the only HTML sink

- Build markup with `` html`...` `` and insert with `render(el, html`...`)` from `js/core/escape.js`.
  Every `${…}` is escaped; nested `html` results and arrays compose.
- `raw()` only for constant markup written in source (icons). Never for API data or `err.message`.
- CI fails on `innerHTML` anywhere except `js/core/escape.js`. No inline `onclick=` or `<script>`:
  the CSP (`src/api/security_headers.py`) only allows the hashed theme bootstrap.
- Dynamic class names built from data (`tone-${x}`) must be added to `purgecss_safelist.json`.

## Dialogs and forms (`js/components/form-field.js`)

- `formDialog(prefix, title, inner)` → modal `<dialog>` with a "Hủy" button, removed on close.
- `field(prefix, id, label, control, hint)` → visible label, hint, `.field-error` slot; the control
  needs `id="<prefix>-<id>"` and `aria-describedby`.
- Validate on submit: `showFieldErrors(form, summary, prefix, errors)` fills per-field errors, sets
  `aria-invalid`, renders the error summary and **focuses it**; `wireSummary(root, summary)` makes the
  summary links focus their field.
- `pending(button, 'Đang lưu…')` disables the submit button and returns a restore function: call it
  in `finally`.
- Destructive or state-changing confirmations: `confirmDialog({ prefix, title, body, confirmLabel,
  onConfirm })`. Focus starts on "Hủy"; an error thrown by `onConfirm` is shown inside the dialog.
- Numbers typed in VN format go through `parseNumber` ("124.600", "1,5"). AI failures use
  `aiErrorMessage(err)`.
- Examples: `screens/ticker/trade-dialog.js`, `screens/plans/plan-dialog.js`,
  `screens/derivatives/position-dialog.js`, `screens/board/watch-dialog.js`.

## Colour, numbers, copy

- VN price colours: tokens `--up` (xanh, tăng), `--down` (đỏ, giảm), `--ref` (vàng, tham chiếu),
  `--ceil` (tím, trần), `--floor` (cyan, sàn) in `css/tokens.css`, AA in both themes via
  `light-dark()`. Pick the tone with `priceTone(price, { ref, ceil, floor })`.
- Colour is never the only signal: always add `+`/`−`, an arrow, or the words "trần"/"sàn"
  (`fmtPct` signs by default).
- A probability always comes with its episode count and confidence (`fmtFreq`, `tally`,
  `confidenceLabel`); below `MIN_EPISODES` say there is not enough evidence.
- Calm UI: no blinking, countdowns or gamification. Respect `prefers-reduced-motion`.
- All visible text in Vietnamese **with diacritics**, except securities terms, which use the
  English term from `docs/glossary.md` (Entry, Stop-loss, P&L, Base rate…); code and comments in English. Dates and times
  in ICT via `format.js`.
- Ratios from the API are fractions (0.0533), formatted on the client.

## Build, cache, test

```bash
python build_bundle.py --target app --no-purge   # PurgeCSS not installed here; CI checks the bundle is up to date
node --test src/api/static/app/tests/*.test.js
```

- After changing any JS or CSS, bump `?v=` on both the stylesheet and `main.js` in
  `src/api/static/app/index.html` (`login.html` carries its own `?v=` for `login.css`/`login.js`).
- Add or extend a `tests/<screen>.test.js` for each pure view or helper you touch.

## Visual check (Playwright)

Run the API locally (`uvicorn src.api.app:app --port 8000`; with `DASHBOARD_API_KEY` empty, loopback
is allowed). Playwright is not a project dependency: install it outside the repo env if needed and
do not add it to `pyproject.toml`. Mock data instead of touching a real DB:

- `page.route("**/api/v2/screens/<name>*", ...)` → fulfil with a fixture envelope; also mock
  `/api/v2/shell/market-strip` and any `/api/v1/*` write the flow calls.
- Capture each state you changed: ready, empty, error (route returns 500), partial.
- Matrix: `color_scheme` light + dark × viewport 1440×900 + 390×844. Assert
  `document.documentElement.scrollWidth <= innerWidth` (no horizontal scroll).
- Keyboard pass: Tab through, Esc closes dialogs, focus visible and not hidden under the header or
  bottom nav. Re-run with `reduced_motion="reduce"`.

## Done = MASTER.md §7

Light + dark, 1440 + 390 px, 200 % zoom, keyboard, reduced motion, contrast measured, min 12 px text
and ≥ 24 px targets, loading/empty/error states in Vietnamese, Phosphor icons only, safelist
updated, `?v=` bumped. UI PRs do not mix with pure backend PRs; describe the PR in Vietnamese with
before/after screenshots.
