# Frontend audit: vanilla-JS dashboard

Scope: `src/api/static/dashboard/` (index.html 900 lines, 61 JS files, 34 CSS sources and the bundle). This was a read-only review. Every claim below was checked against the code. Paths are relative to `src/api/static/dashboard/` unless they start with `src/api/` or the repo root. XSS and innerHTML safety were out of scope.

Scratch data reused and re-verified: concat.css, purged.txt and dead_bundle.txt were recomputed as `purged_v2.txt`/`dead_bundle_v2.txt`; a DOM-ID cross-check is in `js_ids.txt`/`html_ids.txt`.

---

## 1. Information architecture

### 1.1 Shell and routing
- Tabs are handled by `js/modules/app-tabs.js`. Tab state is synced to `location.hash` through `history.pushState` (`app-tabs.js:72-76`) and listens for `popstate`/`hashchange` (`:146-147`). This gives a basic hash router.
  - `#board|#derivatives|#paper|#thesis|#context` work as deep links. Legacy `#cluster-a..e` hashes still resolve (`:20-26`), and a hash naming any element ID opens the tab that holds it and scrolls to it (`:101-110`).
  - Other modules can open a tab with the custom events `navigate:thesis` and `tab:reveal`, or with the `[data-scroll-to]` attribute (`:150-170`).
  - Gaps: the selected thesis (`state.selectedThesisId`), the open base-rate drawer, the brief morning/EOD sub-tab, the decisions/lessons sub-tab, the accuracy range and the RRG ticker cannot be deep-linked or restored with Back.
- Keyboard support for the tablist follows the ARIA pattern: roving tabindex, arrow keys, Home and End (`app-tabs.js:125-139`). `aria-orientation` changes at 900px.

### 1.2 Per-tab inventory (panel → JS function → endpoint → backend route file)

All routes are mounted under `/api/v1` (`src/api/app.py:191-204`).

**Tab `board`: "Portfolio & Watchlist"** (`index.html:106-203`)

| Panel / overlay | JS | Endpoint | Route file |
|---|---|---|---|
| `#alertsTriggeredStrip` | `dashboard-loader.js:renderAlertsStrip` via `loadDashboard` | GET `/readmodel/dashboard/alerts/triggered` | readmodel.py:266 |
| `#catalystUrgentStrip` | `market/catalyst-urgent.js` via `loadDashboard` | GET `/readmodel/dashboard/catalysts/upcoming?days=30` | readmodel.py:215 |
| `#boardRoot` (main table) | `board/board.js:loadBoard` (`:239`) | GET `/board` | board.py:25 |
| plan lights on board rows | `plans/plans.js:getPlanLights` | GET `/plans` | plans.py:166 |
| `#actionSurface` | `dashboard-loader.js:renderActionSurface` | stats + catalysts (shared with the KPI strip) | readmodel.py:103/215 |
| `#thesisDigestStrip` (injected) | `today-loop-loader.js:loadTodayLoop` (lazy, IntersectionObserver) | GET `/today-loop` | today_loop.py:77 |
| `<details #positionsDetails>` → `#portfolioSection` | `portfolio-loader.js:loadPortfolio` (`:83-86`) | GET `/readmodel/dashboard/portfolio/trades`, `/readmodel/dashboard/portfolio` | readmodel.py:349/388 |
| → `#watchlistSection` | `watchlist-loader.js:loadWatchlist` (`:44-55`) | GET `/watchlist`, then **one GET `/market/quote/{t}` per ticker** | watchlist.py:55, market.py:70 |
| Drawer: base rate (`aside.br-panel role=dialog`, focus trap) | `board/baserate-drawer.js:_load/_loadTrack` (`:455,478`) | GET `/market/baserate/{t}?holding=`, then `/market/baserate/{t}/track-record` | market.py:228/266 |
| Modal (div): Quick trade | `portfolio/quick-trade.js` | GET `/readmodel/dashboard/theses?status=active&ticker=` (`:232`), POST `/pretrade/check` (`:318`), GET `/portfolio/sizing-preview` (`:436`), POST `/portfolio/buy|sell` (`:541`) | readmodel.py:127, pretrade.py:47, portfolio.py:617/243/306 |
| Modal (div): Adjust position | `portfolio/adjust-position.js` | POST `/portfolio/adjust` (`:231`), PUT `/portfolio/positions/{t}` (`:280`), GET `/portfolio/trades?ticker=` (`:323`) | portfolio.py:386/463/528 |
| Modal (div): Lock position | `portfolio/lock-position.js:197` | PUT `/portfolio/positions/{t}` | portfolio.py:463 |
| `<dialog #watchlistAddModal>` | `watchlist-loader.js:handleAddTicker` | POST `/watchlist`; DELETE `/watchlist/{t}`; PATCH `/watchlist/{t}/note`; POST `/watchlist/scan` | watchlist.py:32/65/81/117 |

**Tab `derivatives`** (`index.html:206-210`). Loaded lazily on first activation (`app.js:194-196`).

| `#derivativesRoot` | `derivatives/derivatives.js:loadDerivatives` (`:356`, runs 4 requests in parallel with `allSettled`) | GET `/derivatives/contracts`, `/derivatives/hedge?…`, `/derivatives/vn30/baserate`, `/derivatives/basis?days=730` | derivatives.py:106/136/127/115 |
|---|---|---|---|

**Tab `paper`** (`index.html:215-219`). Loaded lazily.

| `#paperRoot` (+ SVG P&L chart) | `derivatives/sim.js:loadSim` (`:394`), `setInterval` every 60s (`:377`) | GET/PUT `/derivatives/sim`, POST `/derivatives/sim/reset` | derivatives.py:332/342/382 |
|---|---|---|---|

**Tab `thesis`: "Kế hoạch & Quyết định"** (`index.html:224-452`)

| Panel / overlay | JS | Endpoint | Route |
|---|---|---|---|
| `#plansRoot` | `plans/plans.js:loadPlans` (`:274`), check (`:252`), explain (`:230`) | GET `/plans`, POST `/plans/check`, POST `/plans/{id}/explain` | plans.py:166/213/231 |
| `<dialog>` plan form (created dynamically) | `plans/plan-form.js:52,187,244` | GET `/plans/suggest`, POST `/plans` | plans.py:110/181 |
| `<details #thesisAdvanced>` → KPI strip (5 cards) | `dashboard-loader.js:renderSummary` | GET `/readmodel/dashboard/stats`, `/readmodel/dashboard/scan/latest`, `/briefing/feedback-summary`, `/readmodel/dashboard/portfolio/trades` | readmodel.py:103/230/349, briefing.py:61 |
| `#attentionKpi` | `attention/attention-loader.js:23` (raw `fetch`) | GET `/readmodel/dashboard/attention?limit=` | readmodel.py:411 |
| `#tierBreakdown` | `renderTierBreakdown` | GET `/readmodel/dashboard/theses/aggregate` | readmodel.py:172 |
| `#thesesTableWrap` + per-row spark | `render-thesis-table.js`, `conviction-timeline/spark.js:95` | GET `/readmodel/dashboard/theses?status=`; **GET `/thesis/{id}/conviction-timeline` once per row** plus the Chart.js CDN | readmodel.py:127, thesis.py:402 |
| Heatmap → breakdown panel | `render-heatmap.js:128`, `breakdown-panel.js:205,313-314` (raw `fetch`) | GET `/thesis/{id}`, `/thesis/{id}/reviews/latest`, POST `/thesis/{id}/review` | thesis.py:237/737/691 |
| `#thesisDetail` | `thesis-service.js:loadThesisDetail` (`:239`), with 5 `requestIdleCallback` sub-loads | GET `/thesis/{id}`, `/market/context/{t}` (fallback `/market/quote/{t}`), `/market/ohlcv/{t}`, `/readmodel/thesis/{id}/review-timeline`, `/readmodel/thesis/{id}/conviction-timeline`, `/readmodel/thesis/{id}/timeline` | thesis.py:237, market.py:117/70/180, readmodel.py:475/494/458 |
| AI review / apply | `thesis-service.js:311,360`; `app.js:335` | POST `/thesis/{id}/review`, GET `/thesis/{id}/recommendations`, POST `.../recommendations/apply` | thesis.py:691/761 (**the apply path in `app.js:336` is `/recommendations/apply`, but the backend expects `/recommendations/{recommendation_id}/apply` at thesis.py:779**; this flow is also unreachable, see F-02) |
| `<dialog>` thesis/assumption/catalyst/delete | `thesis-form.js` | POST/PATCH/DELETE `/thesis`, `/thesis/{id}/assumptions[/id]`, `/catalysts[/id]`, `/close|reactivate|invalidate`; POST `/thesis/suggest` | thesis.py:179-665, 122 |
| `<details #backtestDetails>` (lazy on open) | `dashboard-loader.js:loadBacktesting` (`:446-450`) | GET `/readmodel/dashboard/backtesting/verdict-accuracy`, `/thesis-performances` | readmodel.py:314/320 |
| Decisions + lessons; `<dialog #decisionModal>` | `decision/decision-loader.js` (lazy import) `:142,164,270,301,319,351` | GET `/decisions`, `/lessons`, POST `/decisions`, POST `/decisions/{id}/evaluate`, GET `/decisions/{id}/replay`, GET `/thesis?status=active` | decisions.py:189/280/150/211/235, thesis.py:214 |
| `#accuracyPanel` (IntersectionObserver) | `accuracy/accuracy-loader.js:221` | GET `/readmodel/dashboard/accuracy?days=` | readmodel.py:114 |

**Tab `context`: "Bối cảnh"** (`index.html:457-550`)

| Panel | JS | Endpoint | Route |
|---|---|---|---|
| `<details #briefCollapsible>` morning/EOD | `render-brief.js:renderSnapshots` via `loadDashboard`; generate `brief-generate.js:30` | GET `/briefing/latest?phase=morning|eod`, POST `/briefing/{phase}/generate` | briefing.py:34/79 |
| Brief feedback | `brief-feedback.js:55` | POST `/briefing/{id}/feedback` | briefing.py:146 |
| (unwired) feedback summary | `brief-feedback.js:26,98` | `/api/v1/dashboard/brief/feedback-summary`: **no such route** (the real ones are `/readmodel/dashboard/brief/feedback-summary` and `/briefing/feedback-summary`) | — |
| `#engineStatusStrip` | `today-loop-loader.js:86` | GET `/readmodel/dashboard/today-loop` | readmodel.py:445 |
| `#signalsFeed` | `renderSignalsFeed` | GET `/readmodel/dashboard/signals/recent?days=7&limit=30` | readmodel.py:281 |
| `#catalystList` | `renderCatalystCalendar` | catalysts/upcoming | readmodel.py:215 |
| `<details #rrgPanel>` (lazy on open) | `leaderboard/rrg-chart.js:237-238,1376` | GET `/rrg/thesis?lookback_weeks=…`, `/readmodel/dashboard/portfolio/trades`, GET `/rrg/rotation/{t}` on click | rrg.py:45/143, readmodel.py:349 |

### 1.3 Load strategy (`app.js:363-420`)
- **Tier A** (blocks): `loadBoard`, `loadPlans`, `loadDashboard` (12 GETs feeding the board, thesis and context tabs), `loadPortfolio`, `loadWatchlist`.
- **Tier B** (`setTimeout` 100ms): `loadAttentionPanel`, `loadDecisions`.
- **Tier C**: `#accuracyPanel` loads on intersection, which only happens once the thesis tab is visible. `#todayDuoRow` loads on intersection. RRG and backtest load when their `<details>` is opened.
- **Not every tab loads eagerly, but most hidden content does.** Board, thesis and context data is fetched at boot even though only the board tab is visible. Derivatives and Paper are lazy on first activation. The thesis table sits in a collapsed `<details>` on a hidden tab, yet it still renders a Chart.js spark per row. That pulls Chart.js from the CDN and makes N `/conviction-timeline` requests at boot (`render-thesis-table.js:382-383`, `spark.js:84-95`).
- **Static boot module graph**: 47 ES modules, about 454 KB unminified, imported statically from `app.js`, with no bundler. JS/CSS are served with `no-cache, must-revalidate` (`src/api/app.py:75-100`), so each of the 47 modules is revalidated on every load.

### 1.4 Sequential awaits that could run in parallel
| Where | What |
|---|---|
| `today-loop-loader.js:72-79` | `await fetchTodayLoop()` and then `await loadEngineStatus()`: two independent GETs run in series. This repeats every 10 minutes. |
| `baserate-drawer.js:455-461` | Base rate, then track-record. The track-record URL is known up front, so it is a waterfall. |
| `spark.js:84-95` | `await ensureChartJs()` before `getJson(conviction-timeline)`, repeated for each row. |
| `app.js:262-268` (`onThesisSaved`) | `await loadDashboard(); await loadThesisDetail(); await loadPortfolio(); await loadWatchlist();` all run in series. |
| `app.js:110-115` (`decision:created`) | `await loadThesisDetail(); await loadDecisions();` in series. |
| `thesis-form.js:121-132` | One POST per new assumption or catalyst, run in series. |
| `watchlist-loader.js:48-55` | Already parallel, but N+1: one `/market/quote/{t}` per watchlist ticker. |
| OK | `loadDashboard` runs critical and deferred groups in parallel. `loadBacktesting`, `loadDerivatives`, `loadPortfolio` and `syncNewDetailItems` lookups are parallel. |

### 1.5 Polling
| Job | Mechanism | Interval | Notes |
|---|---|---|---|
| portfolio | `RefreshScheduler` (`portfolio-loader.js:128-139`) | 60s from 09:00 to 15:00 on weekdays in **browser local time**, otherwise 10 min | Runs even when the board tab is hidden or `#positionsDetails` is collapsed. |
| attention | `RefreshScheduler` (`attention-loader.js:258`) | 5 min | |
| today-loop | `RefreshScheduler` (`today-loop-loader.js:97`) | 10 min | 2 serial GETs. |
| paper sim | raw `setInterval` (`sim.js:377`) | 60s | Guarded by visibility and `offsetParent`. It is never cleared and bypasses the scheduler. |
| **board (`/board`), plans, KPI strip, decisions** | none | — | The main panel of the default tab never refreshes itself; only the "Tải lại" button refreshes it. |

The `RefreshScheduler` (`utils/refresh-scheduler.js`) pauses while the page is hidden and staggers resumes by 500ms. That part is well designed.

---

## 2. JS module graph

### 2.1 Sizes (bytes)
Largest: `leaderboard/rrg-chart.js` 60,683 (1,404 lines) · `portfolio/quick-trade.js` 30,049 · `board/baserate-drawer.js` 26,185 · `portfolio/adjust-position.js` 25,067 · `dashboard/dashboard-loader.js` 23,880 · `derivatives/sim.js` 23,390 · `thesis/thesis-form.js` 22,364 · `thesis/thesis-service.js` 21,498 · `app.js` 19,994 · `thesis/render-thesis-table.js` 19,231 · `briefing/render-brief.js` 17,954 · `decision/decision-loader.js` 16,846 · `portfolio/portfolio-renderer.js` 16,556 · `derivatives/derivatives.js` 15,620. Utilities are small: format 3.5K, dom 0.9K, client 4.3K, icons 8.5K. Fan-in: `api/client.js` 26, `utils/format.js` 24, `utils/dom.js` 15, `utils/icons.js` 14.

### 2.2 Import edges that break `js/modules/dashboard/README.md` ("no imports between siblings")
```
board/board.js            -> plans/plans.js                (getPlanLights)
plans/plans.js            -> board/baserate-drawer.js      (fmtVnd, fmtPct, signClass, fmtDateVi, openBaserateDrawer)
plans/plan-form.js        -> board/baserate-drawer.js      (fmtVnd)
derivatives/derivatives.js-> board/baserate-drawer.js      (formatters + drawer)
derivatives/sim.js        -> board/baserate-drawer.js      (formatters)
board/baserate-drawer.js  -> portfolio/quick-trade.js      (dynamic import)
dashboard/dashboard-loader.js -> thesis/{render-thesis-table,thesis-service,thesis-form}, briefing/render-brief, backtesting/render-backtesting, market/catalyst-urgent
leaderboard/rrg-chart.js  -> thesis/thesis-service.js      (loadThesisDetail)
```
That is 13 edges. In practice `baserate-drawer.js` is used as a formatting library, which is why it has fan-in 5. The README itself is stale: it lists `wire-detail-actions.js` and `scan/render-scan.js`, which do not exist, and omits 12 of the 16 module folders.

### 2.3 Duplicate module instances caused by mismatched `?v=` (verified)
The same file imported with different query strings becomes a **separate module instance** in ESM.
- `api/client.js` is imported both with `?v=1` (25 importers) and without a query (`accuracy-loader.js:11`, `dashboard-loader.js:33`). As a result the in-flight GET de-duplication map in `client.js:5` is split across two instances.
- `utils/dom.js` is imported unversioned at `dashboard-loader.js:34,46` and with `?v=1` elsewhere.
- `utils/format.js` is imported unversioned at `accuracy-loader.js:12` and with `?v=1` elsewhere.

Because the server already sends `must-revalidate` on JS, the hand-maintained `?v=N` (values 1 to 7) adds no cache benefit and causes this bug.

### 2.4 `window.*` globals
- `window.QuickTrade`, `window.AdjustPosition`, `window.LockPosition` and `window.__qtRefreshHoldings` are set in `portfolio-loader.js:59-69` and read in `portfolio-renderer.js:92-99`, `adjust-position.js:250,297,526`, `lock-position.js:215` and `quick-trade.js:556`. This is leftover IIFE-era coupling between ES modules that could import each other directly.
- `window.Chart` is the Chart.js UMD global, loaded twice (see §3).
- Legacy file `js/quick-trade.js` (10,881 B) is an IIFE that sets `window.QuickTrade` and posts to `${window.__STOCK_API_BASE}/trades`, an endpoint that does not exist. **Nothing imports or loads it**; `index.html:896-897` confirms it was replaced. It is dead code.

### 2.5 Event binding
- 1 inline handler: `index.html:466` (`onclick="event.stopPropagation()"` on the brief tab bar inside `<summary>`). JS templates have 0 inline handlers.
- `addEventListener` appears 185 times. The main users are app.js (25), thesis-form (19), rrg (15), adjust (14) and quick-trade (12). Delegation is used in board, app-tabs, rrg and the modal `[data-close]`.
- Module-level `document.addEventListener('keydown', …)` listeners for Escape are registered in quick-trade (`:266`, with no "is open" guard), adjust (`:378,440`) and lock (`:239`).
- An app-wide event bus runs on `document` CustomEvents (`decision:*`, `trade:confirmed`, `watchlist:*`, `thesis:lifecycle-changed`, `dashboard:rendered`, `tab:*`). It is undocumented and has no central list.

### 2.6 Duplicated helpers
| Helper | Copies |
|---|---|
| HTML escape | `utils/format.js:63 esc` plus private `_esc` in `portfolio-renderer.js:35`, `breakdown-panel.js:175`, `rrg-chart.js:1398`, `catalyst-urgent.js:101`, `quick-trade.js:451 _escQt`, and legacy `js/quick-trade.js:271` (7 implementations). |
| Number/VND/% formatters | `utils/format.js` (fmt, fmtPct), `utils/market-badges.js` (fmtSignedPct, fmtTimeShort), `baserate-drawer.js:38-77` (fmtNum, fmtVnd, fmtPct, fmtProb, fmtSignedPct, fmtPp, fmtDateVi), `dashboard-loader.js:77 fmtVnd`, `quick-trade.js:445 _fmtVnd`, `lock-position.js:33 _fmt`, `portfolio-renderer.js:33-34 _fmtNum/_fmtPct`, `render-backtesting.js:23,35`, `accuracy-loader.js:20 pct`, `sim.js:39-41,152`, `derivatives.js:40-41`, `today-loop-renderer.js:31,145`. There are 3 different `fmtPct` and 3 different `fmtVnd`; `toLocaleString('vi-VN')`/`fmtVnd` sites total 54. |
| Fetch wrapper | `api/client.js getJson/sendJson`, bypassed by **18 raw `fetch()` calls** in attention-loader, adjust, lock, quick-trade, brief-feedback, today-loop-loader, render-heatmap and breakdown-panel. Those calls miss the de-duplication, the `no-store` setting and the readable error text (`client.js:73-90`). |
| Toast | `utils/dom.js:showToast` (no `role="status"`) plus 3 private `_showToast` implementations with inline `cssText` in quick-trade (`:588`), adjust (`:393`) and lock (`:254`). |
| Modal shell | 7 `<dialog>` elements (6 in `index.html`, 1 created in `plan-form.js:52`), 3 hand-built `div.qt-backdrop[role=dialog]` modals (quick-trade, adjust, lock) each with its own `_ensureModal/_closeModal/_showError/_hideError`, and 1 `aside` drawer with a proper focus trap (baserate). |
| `cssVar()` | `render-price-chart.js:29` and `conviction-timeline/chart-utils.js:54` |
| Chart.js loader | `render-price-chart.js:132-180` (chart.js **4.4.0**) and `chart-utils.js:16-48` (chart.js **4.4.3**) |
| Loading/error HTML | Every module writes its own markup; see §5. |

### 2.7 Responsibilities of the large or confusing files
- **`leaderboard/rrg-chart.js` (60 KB, 1,404 lines)** does all of the following: fetch with a serial guard (`loadRRG` `:218`); localStorage prefs for extra tickers, hidden tickers and view mode (`:97-135`); viewport math (nice ticks, auto-view, equal aspect, pan and zoom, `:137-216`); canvas drawing of quadrants, trails, heads, velocity arrows and labels (`_drawCanvas :960`, `_drawTicker :1120`); fade animation (`:307`); hit-testing and tooltip (`:596-650, 946`); a detail side panel with the AI rotation fetch (`:655-790, 1374`); a quadrant summary bar (`:366`); filter chips with keyboard support (`:415-578`); a legend with SVG sparklines (`:1295-1372`); a ResizeObserver; canvas a11y; and its own `_esc`. It also imports `thesis-service` to open a thesis detail, which belongs on the event bus instead.
- **`js/quick-trade.js` vs `js/modules/portfolio/quick-trade.js`**: the root file is the dead IIFE (an older, smaller feature set posting to `/trades`). The module is the live version. It provides the B/S modal, thesis dropdown or locked badge, pre-trade AI check (`/pretrade/check`), sizing preview, lock warning, buy/sell submit, the "Không giao dịch — ghi quyết định GIỮ" path that dispatches `decision:open`, the `trade:confirmed` and `decision:logged` events, B/S button injection into table rows, and a private toast.
- **`portfolio/adjust-position.js` (25 KB)**: a modal for stock-dividend or split adjustment (POST `/portfolio/adjust`) and for editing qty/avg (PUT positions), a trade-history list, **plus** a per-row "⋯" overflow menu (positioning, outside-click and Escape handling) whose lock item calls `window.LockPosition`. That mixes a modal with a row-menu component.
- **`dashboard/dashboard-loader.js` (24 KB)**: an orchestrator that fires 12 GETs and renders into all three non-derivatives tabs. It covers the KPI summary, action surface, alerts strip, signals feed (with client-side grouping logic at `:188-255`), tier breakdown, thesis table, heatmap, catalyst calendar, brief snapshots, verdict accuracy, backtesting, delete-thesis wiring and a review-done listener. It is a god-module, and the README's own rule ("no business logic") is broken by `_groupClientSide`.

### 2.8 Proposed split (incremental; no framework needed)
```
js/
  core/        api.js (single client, typed endpoints map), events.js (named bus + constants),
               router.js (app-tabs + hash params: ?thesis=ID&drawer=TICKER),
               scheduler.js (RefreshScheduler + per-tab activity gating), state.js, theme.js
  utils/       format.js (ONE fmtNum/fmtVnd/fmtPct/fmtSignedPct/fmtDate/esc), dom.js, icons.js
  components/  modal.js (<dialog> wrapper: open/close/focus/return-focus/error slot),
               drawer.js (from baserate-drawer focus-trap), toast.js (role=status, single impl),
               states.js (loading/empty/error+retry templates), overflow-menu.js, kpi-card.js, table.js
  charts/      chartjs-loader.js (one pinned version + SRI), line-chart.js (price mini + conviction dual),
               spark.js (SVG sparkline used by rrg legend, accuracy bars, sim P&L, conviction spark),
               rrg/ {data.js, viewport.js, draw.js, interaction.js, legend.js, detail-panel.js}
  screens/     board/ (board, baserate-drawer UI, positions, watchlist, trade-modals/{quick-trade,adjust,lock})
               derivatives/, paper/, plans-decisions/ (plans, thesis, decisions, accuracy, backtesting),
               context/ (brief, signals, catalysts, engine-status, rrg mount)
               Each screen exports mount()/refresh()/unmount() and fetches its own data.
  app.js       router + theme + screen registry only
```
Order of work: (1) a single `format.js`/`esc` and the client import fix; (2) `components/modal|toast|states`; (3) split `dashboard-loader` into per-screen loaders so hidden tabs stop loading at boot; (4) split rrg into `charts/rrg/*`; (5) delete `js/quick-trade.js` and the `window.*` bridges.

---

## 3. Charts inventory
| Chart | Location | Tech | Data |
|---|---|---|---|
| RRG scatter, trails and velocity arrows | `rrg-chart.js:960-1268` | hand-written Canvas 2D, DPR-aware, rAF fade | `/rrg/thesis` |
| RRG legend sparklines (32×20) | `rrg-chart.js:1339` | inline SVG `<polyline>` | same |
| Price mini chart, 30 days, with entry/target/stop | `render-price-chart.js:120-200` | **Chart.js 4.4.0** + annotation 3.0.1 (CDN, self-loaded) | `/market/ohlcv/{t}` |
| Conviction dual-axis (score vs price) | `conviction-timeline/chart-utils.js:140 buildDualChart`, `renderer.js` | **Chart.js 4.4.3** + annotation 3.0.1 (`ensureChartJs`) | `/readmodel/thesis/{id}/conviction-timeline` |
| Conviction spark, one per thesis-table row | `conviction-timeline/spark.js:23` | Chart.js canvas, one instance per row | `/thesis/{id}/conviction-timeline` (**a different endpoint for the same series**) |
| Paper P&L, Follow vs Fade | `sim.js:185-200, 283` | inline SVG with pointer crosshair and tooltip | `/derivatives/sim` |
| Accuracy daily bars | `accuracy-loader.js:140-146` | inline SVG `<rect>` | `/readmodel/dashboard/accuracy` |
| Health heatmap cells | `render-heatmap.js:43-68` | DOM divs with CSS colour classes | theses |
| Exposure bar | `portfolio-renderer.js:267` | DOM segments with inline `style` widths and **hard-coded palette hex** | portfolio |
| Base-rate path bar | `baserate-drawer.js:173` | DOM bar, `role=img` | baserate |

Shared code: only `conviction-timeline/chart-utils.js` (loader, `cssVar`, `hexToRgba`), and only conviction uses it. **Duplicated**: two Chart.js loaders pinning different versions (4.4.0 and 4.4.3). If the price chart and a spark race, both versions can be injected. There is no SRI `integrity` attribute. Each chart has its own colour-resolution code, and `render-price-chart.js:149-151` hard-codes `#22c55e/#ef4444/#6366f1`, ignoring the theme tokens. Four separate SVG sparkline/bar generators exist (rrg legend, accuracy, sim, watchlist icons aside). Chart.js handles two line charts that SVG could cover, so dropping the CDN entirely is feasible.

---

## 4. CSS

### 4.1 Files (bytes) and cascade order (`dashboard.css:18-51`; `build_bundle.py` concatenates in this order)
1 variables.css 15,756 · 2 hsc-tokens.css 7,753 · 3 reset.css 5,669 · 4 utilities.css 6,211 · 5 buttons 3,402 · 6 badge 3,401 · 7 modal 12,072 · 8 toast 1,234 · 9 tabs 2,421 · 10 topbar 6,626 · 11 modules/layout 10,441 · 12 thesis 29,560 · 13 quote-strip 5,161 · 14 briefing 17,212 · 15 backtesting 7,529 · 16 watchlist 10,908 · 17 decision 12,159 · 18 leaderboard 14,287 · 19 decision-kpi 5,759 · 20 action-surface 16,393 · 21 today-loop 8,965 · 22 conviction-timeline 11,226 · 23 portfolio 13,473 · 24 signals-alerts 8,543 · 25 catalyst-calendar 11,460 · 26 css/signals 5,704 · 27 **base/layout 5,026** · 28 **base/nav 6,197** · 29 css/quick-trade 22,697 · 30 css/heatmap 10,888 · 31 inline-migrated 11,791 · 32 market-context 8,286 · 33 accuracy 6,701 · 34 investor 37,959.

Sources total 362,870 B. The bundle is 219,980 B (`?v=61`), with comments stripped and PurgeCSS applied.

Observations:
- Two `layout.css` files exist, and `base/layout.css` and `base/nav.css` load **after** the module files (positions 27-28), so the cascade is inverted.
- Three files sit loose in `css/` rather than `css/modules/`.
- `investor.css` (38 KB) is a catch-all for board, plans, base-rate drawer, derivatives, paper and shell tabs.
- `dashboard.css` is not referenced by `index.html`, which links the bundle directly (`index.html:27`). It only serves as the build manifest.

### 4.2 Tokens
- `hsc-tokens.css` (123 custom properties) is the only file with `[data-theme]` blocks (`:84` light, `:137` dark, `:186` legacy alias `:root`). `variables.css` (95 properties) maps semantic names to `--hsc-*`.
- Font tokens live in `reset.css:14-18`, not in a token file. `--font-display` names `'Inter Display'`, which Google Fonts does not serve; the request returns only Inter and IBM Plex Mono (verified), so it silently falls back. `'ui-monospace'` is quoted, which stops it working as a generic family.
- The type scale has `--text-2xs` 10px and `--text-xs` about 10.9px (`variables.css:82-83`).

### 4.3 Metrics
| Metric | Value |
|---|---|
| Hex literals in CSS outside the two token files | **173** (37 unique). 129 of them are `var(--x, #hex)` fallbacks and **44 are raw**: heatmap.css 16, thesis 6, conviction-timeline 6, quick-trade 4, investor 3, others 1-2. |
| `rgb()/rgba()` literals outside token files | 157 |
| Hex literals in JS | 73 (rrg-chart 18, conviction constants 14, portfolio-renderer 10, render-price-chart 8). None of these follow the theme. |
| `!important` | 25 in sources (utilities.css 15) and 11 in the bundle |
| Inline `style="…"` | index.html 4. **JS templates 149** (render-thesis-table 36, thesis-service 14, thesis-suggest 10, conviction renderer 9, rrg 9, render-brief 8). Plus 43 `el.style.*` or `cssText` assignments. |
| `?v=` in index.html | bundle `?v=61`, app.js `?v=46`. Module imports carry hand-bumped `?v=1..7`, inconsistently (§2.3). |

### 4.4 `inline-migrated.css` (11.8 KB)
This is the old `<style>` block from index.html ("Wave 5f"), moved as-is. It holds the KPI strip grid (its comments say 7 columns, but the markup now has 5 cards), `.panel-duo`, `.brief-collapsible` with the inline brief tabs, `.thesis-status-filter`, and the whole **memory** UI (`.memory-grid`, `.mem-kpi-*`, `.mem-episode-*`, `.mem-signal-chip.*`, `.mem-ep-verdict--*`, skeleton keyframes). The memory panel (`#memoryDetails`) no longer exists in `index.html`, so most of this file is dead and should be split or removed.

### 4.5 Dead and purged selectors
- The bundle has 1,250 classes. 75 are never referenced literally. Of those, 45 are built dynamically (`pl-light--${…}`, `item-card--${…}`, `wl-signal-${slug}` and so on). **About 25 to 30 are truly dead** (around 2%): `kpi-risky/kpi-safe/kpi-trend/kpi-row-divider`, `trend-up/down`, `pnl-pos/neg`, `review-card/meta`, `sidebar-overlay`, `signal-card--alert*`, `is-latest/older/oldest/visible`, `tabnum`, `mono`, `panel-duo--watchlist`, `rrg-tt-hint`, `br-foot-hint`, `alert-chip__priority-dot`, `cv-ev--active`, `col-right`.
- **PurgeCSS removed 175 classes, and at least 18 of them are in use** because they are built from template strings that the safelist does not cover:
  - `acc-verdict-tag--{ai_edge,self_edge,low_adoption}` (`accuracy-loader.js:47`)
  - `avc-verdict--{buy,sell,hold,watch,neutral}` and `avc-fill--{high,mid,low}` (`render-ai-review.js:103,120`)
  - `dq-tag--{live,quote,stale,fallback}` (`market-badges.js:92`)
  - `qt-pt-prio--{high,blocking}` (`quick-trade.js:364`)
  
  These rules exist in source (for example `accuracy.css:62`, `market-context.css:53`) but are **missing from the shipped bundle**, so those badges render unstyled in production.

### 4.6 Price colours and WCAG contrast (computed with the WCAG 2.x relative-luminance formula)
Tokens: `hsc-tokens.css:18-22` (dark/`:root`), `:86-90` (light); the backgrounds `--hsc-n10/n20/n50` are the app, surface and elevated layers.

| Token | Light value | on #FFF | on #F4F6F8 | on #E5EBF2 | Dark value | on #000 | on #14171A | on #2F353D |
|---|---|---|---|---|---|---|---|---|
| up (tăng) | #21A33B | **3.30** ✗ | **3.04** ✗ | **2.75** ✗✗ | #00FF11 | 15.31 | 13.12 | 9.02 |
| down (giảm) | #B82E37 | 6.03 | 5.56 | 5.02 | #FF0011 | 5.26 | 4.51 | **3.10** ✗ |
| ref (tham chiếu) | #8F7611 | **4.40** ✗ | **4.07** ✗ | **3.67** ✗ | #FFD400 | 14.67 | 12.57 | 8.64 |
| ceil (trần) | #9918D9 | 6.02 | 5.56 | 5.02 | #B729FE | 4.76 | **4.08** ✗ | **2.81** ✗✗ |
| floor (sàn) | #147E8F | 4.76 | **4.39** ✗ | **3.97** ✗ | #5ACEE0 | 11.34 | 9.72 | 6.68 |

✗ means below 4.5 (passes AA only for large text); ✗✗ means below 3.0 (fails outright). **Light-theme green (up), the most frequent price colour, fails AA on every surface.** The light theme is the default (`index.html:7-13`). The hard-coded chart colours `#22c55e` (2.28 on white) and `#ef4444` (3.76) are worse.

Naming is inconsistent across 8 parallel schemes: `.up/.down` (briefing.css:15), `.is-up/.is-down` (investor.css:19), `.mv-up/down/ref/ceil/floor` (market-context.css:9-13), `.quote-price--up/down/ceiling/floor/ref`, `.quote-change--up/down`, `.cv-delta--up/down`, `.rrg-tt-vel--up/down`, `.dsb-upside/downside`. Two of them break the VN convention set in hsc-tokens: `.wl-ceil-badge` uses **orange** and `.wl-floor-badge` uses **green** (`watchlist.css:169-170`), where the convention is purple for ceiling and cyan for floor.

---

## 5. UX states and accessibility

### 5.1 Loading, empty and error states (inconsistent)
| Area | Loading | Empty | Error | Retry |
|---|---|---|---|---|
| board | `bd-skel` rows (`board.js:45-52`) | Vietnamese copy plus CTA (`:68`) | `bd-*` + "Thử lại" (`:59-61`) | ✓ |
| plans | `pl-card--skel` | "Chưa có kế hoạch nào." | "Không tải được kế hoạch." | ✓ |
| derivatives / paper | `dv-loading` text | `dv-state` | `dv-state--error role=alert` | ✓ |
| accuracy | `acc-skel` | "Chưa có dữ liệu" | `acc-error role=alert` | ✓ |
| portfolio | skeleton table | — | `section-error`. **Unreachable**, because `allSettled` (`portfolio-loader.js:84`) means failures render as empty. | ✗ |
| watchlist | `<p class=muted style=padding:16px>` text | — | `empty-state` with the raw `err.message` | ✗ |
| decisions | `loading-text` | — | `error-text` "Lỗi tải decisions: …" | ✗ |
| thesis table / KPIs (`loadDashboard`) | `skel` | — | every GET is wrapped in `.catch(()=>null)`, so **the error banner almost never shows** and failures look like empty data | ✗ |
| RRG | `rrg-status` text | "Chưa có thesis active…" | text with `err.message` | ✗ |
| attention | `attn-item--skel` | `attn-empty*` | silent | ✗ |
| today-loop / engine status | none | hidden | only `console.warn`; the strip stays hidden | ✗ |

That is at least 9 class vocabularies and 3 copy styles ("Đang tải…", "Đang tải...", "Chưa tải dữ liệu…"). Retry exists in only 5 of the 11 areas.

### 5.2 Motion
- 23 `@keyframes`. 10 infinite animations: spinners, 5 shimmers, `hm-pulse`, `acc-pulse`, `inv-*`. The flash animations are `flash-up/down` (0.4s, `animate.js:70`), `dec-kpi-flash`, `hm-flash` and `tabFadeIn`. The count-up animation (`utils/animate.js:27`) respects reduced motion.
- `prefers-reduced-motion` is handled in 12 places, but **there is no global rule**. `heatmap.css` (`hm-pulse` infinite, `hm-flash`), `quick-trade.css` (`qtSlideUp`), `investor.css` (`inv-shimmer`/`inv-spin`), `leaderboard.css` (`rrgSpin`) and the **RRG canvas fade animation** (`rrg-chart.js:307`) ignore it.
- There are no countdowns. "Cập nhật HH:MM" stamps target `#kpiUpdatedAt` and `#portfolioUpdatedAt`, **which do not exist in the DOM** (`app.js:180`, `portfolio-loader.js:107`), so data freshness is never shown.
- The theme defaults to light and ignores `prefers-color-scheme` (`index.html:7-13`).

### 5.3 Focus, ARIA and semantics
- `*:focus-visible { outline: 2px solid var(--brand) }` is global, and 13 `:focus-visible` rules exist. Seven rules set `outline:none`; most replace it with a box-shadow, but `.rrg-add-input`, `.cv-ev` and `.qt-input` should be checked.
- ARIA: 97 `aria-*` attributes in index.html and 186 in JS. There are good `role=tab/tabpanel/dialog/alert/img` uses and a `skip-link`.
- Clickable non-button elements:
  - **Heatmap cells** (`render-heatmap.js:53`): `div` with `cursor:pointer` and no role or tabindex, so keyboard users cannot reach them.
  - **Thesis table rows** (`render-thesis-table.js:367`): `tr` with a click handler only, so a thesis cannot be selected by keyboard.
  - The board row click is delegated (`board.js:270`).
  - Elements with `role=button` on div/li: today-loop digest item, attention item, a brief chip and a watchlist chip. These have tabindex; Enter/Space handling should be verified per site.
- Toasts (`utils/dom.js:19`) and the three private toasts have **no `role=status`/`aria-live`**.
- The custom div modals (quick-trade, adjust, lock) set focus on open but have **no focus trap and do not restore focus**. Only the base-rate drawer does it right.
- `aiApplyModal`, `aiApplyModalBody` and `aiApplyConfirmBtn` are referenced by `thesis-service.js:347-357` and `app.js:333-360` but **are not in index.html**, so "Áp dụng gợi ý AI" silently does nothing (`if (!body) return`). Other dead ID references: `portfolioValue*`, `unrealizedPnl*`, `memoryDetails`, `performanceWrap`, `briefFeedbackKpi`, `assumption/catalystSubmitBtn` (these have fallbacks).

### 5.4 Touch targets and breakpoints
- `--btn-h` is 36px and `--btn-h-sm` is 28px (`variables.css:168-169`). These are raised to 44px only for `.primary/.ghost/.danger-btn` and the tab buttons at ≤900px. Still below 44px: `.qt-btn-inline` B/S buttons at **30×28px** (row actions used during trading), `.modal-close` 32×32, `.calls-tab` with 2px padding at desktop widths, and `--btn-h-sm` buttons. There is no `pointer: coarse` media query.
- Breakpoints (bundle): 640px ×13, 900px ×7, 480px ×7, 901px(min) ×3, 860 ×2, 560 ×2, 380 ×2, and one each at 1440, 1200, 760, 600 and 300. That is 12 distinct values; none is tokenised.

### 5.5 Type sizes below 12px
`--text-xs` (about 10.9px) is used 117 times and `--text-2xs` (10px) 39 times, plus 26 literal declarations (`11px` ×10, `.72rem` ×7, `10px` ×2, `.68rem` ×3, `.74rem` ×3, `.7rem` ×1). That totals **about 182 declarations under 12px**, a lot for a numbers-dense dashboard.

### 5.6 English and Vietnamese mixing
`<html lang="vi">`, yet:
- Tab long labels: "Portfolio & Watchlist", "Derivatives" (whose short label is "Phái sinh"), "Paper Trading", next to "Kế hoạch & Quyết định" and "Bối cảnh".
- Section titles: "Relative Rotation Graph", "VNINDEX benchmark".
- Filter: label "Status" with options that show raw enums `active/all/invalidated/closed/paused` (`index.html:306-314`).
- Brief: "Morning Brief"/"EOD Brief" buttons next to "Sáng"/"Cuối ngày" tabs.
- Modals: "Assumptions", "Catalysts", "Assumption", "Catalyst", "Stop loss", "Status", "NEUTRAL" (`index.html:598-781`).
- Heatmap tooltips: "click to see detail", "Health breakdown for …" (`render-heatmap.js:50-56`).
- Error copy: "Lỗi tải decisions", "Lỗi evaluate", "Lỗi scan".

## 6. External dependencies
| Dependency | Where | Notes |
|---|---|---|
| Google Fonts css2 (Inter 400-700, "Inter Display" 500-700, IBM Plex Mono 400/500) | `index.html:19-25` | Preconnect is present; a Vietnamese subset is served. "Inter Display" is not served. Render-blocking stylesheet. |
| Chart.js 4.4.0 UMD (jsdelivr) | `render-price-chart.js:135` | No SRI, injected at runtime |
| Chart.js 4.4.3 UMD (jsdelivr) | `chart-utils.js:34` | Version conflict with the line above |
| chartjs-plugin-annotation 3.0.1 (jsdelivr) | `chart-utils.js:36,42`, `render-price-chart.js:175` | Loaded by two loaders |
| No other CDN scripts | — | No framework, bundler or import map. Favicon is an inline data-URI emoji. |

---

## Findings

| ID | Area | File:line | Sev | Finding | Recommendation | Effort |
|---|---|---|---|---|---|---|
| F-01 | CSS/build | build_bundle.py; purgecss_safelist.json; accuracy-loader.js:47, render-ai-review.js:103,120, market-badges.js:92, quick-trade.js:364 | High | PurgeCSS strips at least 18 classes that are in use (acc-verdict-tag--*, avc-verdict--*, avc-fill--*, dq-tag--*, qt-pt-prio--*), so these badges are unstyled in production. | Add safelist patterns (`/^acc-verdict-tag--/`, `/^avc-(verdict\|fill)--/`, `/^dq-tag--/`, `/^qt-pt-prio--/`), and add a CI check that diffs concat vs bundle classes against `--${` stems in JS. | S |
| F-02 | Feature | thesis-service.js:343-357; app.js:333-360; index.html | High | The `#aiApplyModal` markup is missing, so "Áp dụng gợi ý AI" silently does nothing. The apply URL `/recommendations/apply` also does not match the backend's `/recommendations/{id}/apply` (thesis.py:779). | Restore the dialog markup and send one POST per id, or add a batch endpoint (or use `/ai-review/apply`, thesis.py:807). | S |
| F-03 | JS | accuracy-loader.js:11-12; dashboard-loader.js:33-34,46 | High | Mismatched `?v=` creates duplicate instances of `api/client.js`, `utils/dom.js` and `utils/format.js`, which splits the in-flight GET de-duplication. | Drop `?v=` from intra-module imports (the server already revalidates), or enforce a single version string in a lint step. | S |
| F-04 | A11y/colour | hsc-tokens.css:86-90 | High | Light-theme (default) "up" green #21A33B is 3.0-3.3:1 and fails AA for text; ref and floor are below 4.5 on surfaces. Dark ceil is 2.8 and dark down 3.1 on elevated surfaces. | Darken light up to about #1A7F2E (≥4.5 on #E5EBF2) and ref to about #75600D. Raise dark ceil and down tints, or pair colour with ▲/▼ glyphs. | S |
| F-05 | Perf/IA | app.js:363-420; dashboard-loader.js:337-354 | Med | Every tab's data except derivatives and paper loads at boot (thesis table, sparks, decisions, brief, signals), even though the tabs are hidden and the thesis area sits in a collapsed `<details>`. | Turn each tab into a screen with `mount()` on first `tab:changed`, and split `loadDashboard` by tab. | M |
| F-06 | Perf | render-thesis-table.js:382; spark.js:84-95 | Med | Chart.js is fetched from the CDN and one `/thesis/{id}/conviction-timeline` request runs per thesis row at boot (N+1), each creating a Chart.js instance inside a hidden container. | Use an SVG sparkline fed by a batch field on `/theses`, rendered on reveal. | M |
| F-07 | Perf | watchlist-loader.js:48-55 | Med | N+1 `/market/quote/{t}` requests, one per watchlist ticker. | Add a batch quote endpoint, or include quotes in `/watchlist`. | M |
| F-08 | Charts | render-price-chart.js:132-180; chart-utils.js:16-48 | Med | Two Chart.js loaders pin different versions (4.4.0 and 4.4.3), can double-inject, and have no SRI. | Keep one `charts/chartjs-loader.js` with a pinned version and `integrity`, or self-host; or replace both with SVG. | S |
| F-09 | JS | js/quick-trade.js | Low | A dead 10.9 KB IIFE posts to the non-existent `/trades`. | Delete it. | S |
| F-10 | JS | portfolio-loader.js:59-69; portfolio-renderer.js:92-99; adjust-position.js:250,526 | Med | `window.QuickTrade/AdjustPosition/LockPosition/__qtRefreshHoldings` bridges between ES modules. | Import the modules directly and refresh through `trade:confirmed`. | S |
| F-11 | JS | modules/dashboard/README.md; §2.2 edges | Med | 13 imports between sibling modules. `baserate-drawer.js` doubles as the formatter library (fan-in 5). The README is stale. | Move formatters to `utils/format.js`, route cross-screen actions through the event bus, and update the README. | M |
| F-12 | JS | §2.6 | Med | 7 `esc` implementations, 3 `fmtPct`, 3 `fmtVnd` and more than 10 local formatters. | Keep one `utils/format.js` and lint for local re-definitions. | M |
| F-13 | JS | 18 raw `fetch()` (attention-loader.js:23, quick-trade.js:232,318,436,541, adjust-position.js:231,280,323, lock-position.js:197, today-loop-loader.js:40,86, breakdown-panel.js:205,313-314, render-heatmap.js:128, brief-feedback.js:26,55,98) | Med | These calls bypass the client, so they lose de-duplication, `no-store` and error normalisation. | Route all of them through `api/client.js`. | S |
| F-14 | JS | rrg-chart.js (1,404 lines) | Med | A single 60 KB file mixes data, preferences, viewport math, canvas drawing, interaction, side panel and legend. | Split into `charts/rrg/{data,viewport,draw,interaction,legend,detail}.js`. | M |
| F-15 | JS | dashboard-loader.js | Med | A god-module renders into three tabs and contains business logic (`_groupClientSide` :188). | Split per screen and move signal grouping to the backend or readmodel. | M |
| F-16 | UI | quick-trade.js:29,588; adjust-position.js:31,393; lock-position.js:44,254 | Med | Three hand-built div modals and three toasts duplicate `<dialog>` and `showToast`; they lack a focus trap and focus return. | Build `components/modal.js` on `<dialog>` and a single `toast.js`. | M |
| F-17 | UX | §5.1 | Med | Loading, empty and error states are inconsistent (9 vocabularies), and retry exists in only 5 of 11 areas. | Add `components/states.js` with `loading()`, `empty(msg, cta)` and `error(err, retry)`. | M |
| F-18 | UX | dashboard-loader.js:337-354; portfolio-loader.js:83-90 | Med | Errors are swallowed (`.catch(()=>null)`, `allSettled`), so failures look like "no data" and the error banner is effectively dead. | Track per-request failures and show an error state when a critical GET fails. | S |
| F-19 | IA | app-tabs.js | Low | Tabs have a hash router, but there is no deep link for the selected thesis, the drawer or sub-tabs. | Add query params to the hash (`#thesis?id=12`, `#board?drawer=FPT`). | M |
| F-20 | Perf | today-loop-loader.js:72-79; baserate-drawer.js:455-461; app.js:262-268,110-115 | Low | Serial awaits on independent requests. | Use `Promise.all`. | S |
| F-21 | Data freshness | board.js (no refresh); portfolio-loader.js:119-138 | Med | The default tab's main `/board` table never auto-refreshes, while the collapsed portfolio panel polls every 60s on browser local time. | Have the scheduler refresh the active screen only, and use `Asia/Ho_Chi_Minh` via `Intl` for market hours. | S |
| F-22 | Perf | sim.js:377 | Low | The paper tab uses a raw `setInterval` outside `RefreshScheduler`, and it is never cleared. | Register it with the scheduler and gate it on the active tab. | S |
| F-23 | UX | app.js:180; portfolio-loader.js:107 | Low | The "Cập nhật HH:MM" stamps target IDs that do not exist, so freshness is never shown. | Add the elements, or remove the code. | S |
| F-24 | CSS | dashboard.css:18-51 | Low | `base/layout.css` and `base/nav.css` load after the modules (inverted cascade); `layout.css` is duplicated; `investor.css` is a 38 KB catch-all; three files are loose in `css/`. | Order the cascade as tokens → base → components → screens, and split `investor.css` by screen. | M |
| F-25 | CSS | §4.3 | Med | 44 raw hex and 157 rgba literals in CSS outside the token files, plus 73 hex in JS (charts, exposure palette). These do not follow the theme. | Tokenise (`--chart-*`, `--palette-1..n`) and read them through `cssVar`. | M |
| F-26 | CSS | §4.3 | Med | 149 inline `style="…"` in JS templates and 43 `.style` assignments. | Move them to classes, starting with render-thesis-table (36). | M |
| F-27 | CSS | inline-migrated.css | Low | Mostly the dead memory UI and stale KPI comments. | Delete the `.mem-*` rules and move the remaining rules to their owning files. | S |
| F-28 | CSS | §4.5 | Low | About 25-30 dead classes in the bundle. | Remove them. | S |
| F-29 | CSS | briefing.css:15, investor.css:19, market-context.css:9, quote-strip.css:57, watchlist.css:169-170 | Med | 8 parallel up/down naming schemes. The watchlist ceiling/floor badges use orange and green, against the VN convention of purple and cyan. | Use a single `.px-up/down/ref/ceil/floor` utility mapped to `--hsc-price-*`. | S |
| F-30 | A11y | variables.css:82-83 + 26 literals | Med | About 182 font-size declarations under 12px (10-11px). | Set a 12px floor for data and 11px only for eyebrows; replace `--text-2xs`. | M |
| F-31 | A11y | quick-trade.css (`.qt-btn-inline` 30×28), modal.css (`.modal-close` 32px), variables.css:168-169 | Med | Touch targets below 44px, including the trade B/S buttons in table rows. | Raise them with `@media (pointer: coarse)`. | S |
| F-32 | A11y | render-heatmap.js:53; render-thesis-table.js:367 | Med | Heatmap cells and thesis rows are mouse-only. | Use `<button>`, or add tabindex, `role=button` and Enter/Space handling. | S |
| F-33 | A11y | heatmap.css:386-403, investor.css, quick-trade.css, rrg-chart.js:307 | Low | Infinite pulse, shimmer and spin animations and the canvas fade ignore `prefers-reduced-motion`. | Add a global reduced-motion rule and check `matchMedia` in rrg. | S |
| F-34 | A11y | utils/dom.js:19; quick-trade.js:588 | Low | Toasts have no `role=status`/`aria-live`. | Use one live-region toast container. | S |
| F-35 | Content | index.html:78-86,306-314,535,598-781; render-heatmap.js:50-56 | Low | English and Vietnamese labels are mixed, and raw enum values are shown. | Write a vi string table (`core/i18n.js`) and localise the enum labels. | S |
| F-36 | Theme | index.html:7-13 | Low | The default theme ignores `prefers-color-scheme`. | Fall back to the OS preference when localStorage is empty. | S |
| F-37 | Deps | index.html:24; reset.css:14-18 | Low | "Inter Display" is requested but not served, and quoted `'ui-monospace'` does not work as a generic family. | Remove "Inter Display" from the URL and the token; unquote `ui-monospace`. | S |
| F-38 | Events | index.html:466 | Low | One inline `onclick` remains, which blocks a strict CSP. | Move it to `addEventListener` in brief-tabs.js. | S |
| F-39 | API | brief-feedback.js:26,98 | Low | This code calls the non-existent `/api/v1/dashboard/brief/feedback-summary` (currently unwired). | Point it at `/readmodel/dashboard/brief/feedback-summary`, or delete it. | S |
| F-40 | API | spark.js:95 vs conviction-timeline/renderer.js:270 | Low | The same conviction series is fetched from two endpoints (`/thesis/{id}/…` and `/readmodel/thesis/{id}/…`). | Use the readmodel endpoint only. | S |
