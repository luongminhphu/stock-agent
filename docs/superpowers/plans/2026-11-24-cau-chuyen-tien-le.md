# "Câu chuyện có tiền lệ" Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mỗi mã (danh mục, watchlist, mã lạ vừa nghe mách), VN-Index và VN30F được kể bằng ≤ 3
câu chuyện đời thường có tiền lệ (số lần, lần gần nhất, xấu nhất), điện thoại trước; điều hướng
mới Danh mục · Kiểm tra mã · Thị trường · Phái sinh · Thêm.

**Architecture:** Hai hàm thuần mới trong `stats` (`momentum`, `stories`) — `stories` nhận đầu vào
nguyên thuỷ, chọn điều đáng chú ý, điền khuôn câu tiếng Việt qua `stats.language`. `market.StatsService`
thêm hai phương thức có cache. `readmodel` ghép đầu vào từ `BaseRateReport` + `StatsService` + lệnh
mua và gắn `stories` vào các screen query sẵn có; `api` chỉ thêm DTO. UI thêm `story-card`, màn
Kiểm tra mã, màn Thêm. "Kể kỹ hơn" dùng lại `POST /api/v2/explain` (`kind="story"`), không đổi
backend AI.

**Tech Stack:** Python 3.12, pandas/numpy, Pydantic v2, FastAPI, SQLAlchemy async; vanilla ES
modules + `node --test`.

**Spec:** `docs/superpowers/specs/2026-11-24-cau-chuyen-tien-le-design.md` (đã duyệt 24/11/2026).
Đọc thêm `CLAUDE.md`, `.claude/skills/stock-backend/SKILL.md` (Task 1–6),
`.claude/skills/stock-ui/SKILL.md` (Task 7–10).

## Global Constraints

- Không dự báo, không khuyên mua/bán: mọi `headline` qua `stats.language.check_plain_language`.
- Không đổi golden `tests/characterization` (không `UPDATE_GOLDEN=1`). Không thêm dependency. Giữ `Float`.
- `src/stats` thuần: không import segment khác, không I/O, không log (contract `stats-pure`).
- 11 contract import-linter phải xanh, không thêm `ignore_imports`.
- Mỗi PR ≤ 2 segment; PR backend không trộn UI. Chia PR: **PR1** Task 1–3 (`stats`, `market`) ·
  **PR2** Task 4–5 (`readmodel`, `api`) · **PR3** Task 6 (`readmodel`, `api`) · **PR4** Task 7–10 (UI).
- Ratio là phân số (0.0533 = +5,33%); drawdown là số âm (−0.12 = sụt 12%), như `BaseRateReport`.
- Bằng chứng cấp mã chỉ lấy từ `BaseRateReport.analogs`, tầm `MAIN_HORIZON` = 60 phiên; `stats.*` chỉ quyết định headline.
- Lỗi khối chuyện → `partial` chứa `"stories"`, màn vẫn trả 200; không bao giờ trả `str(exc)`.
- UI: tiếng Việt có dấu, thuật ngữ theo `docs/glossary.md`; `html``+render()`; không inline script;
  màu giá VN luôn kèm dấu `+`/`−`; không nhấp nháy/đếm ngược; tăng `?v=` khi đổi JS/CSS; class sinh
  động vào `purgecss_safelist.json`; checklist MASTER.md §7.
- Commit kết thúc bằng hai dòng attribution của phiên.

## Review Focus

1. Mã mới niêm yết / lịch sử ngắn (không có analog, momentum `Unavailable`) → một chuyện
   `no_history` "Chưa đủ lịch sử để so sánh", không lỗi, không chuyện thiếu bằng chứng. (Task 2)
2. `StatsService` lỗi hoặc chậm với mã lạ → màn Chi tiết mã vẫn trả quote/evidence, `partial`
   có `"stories"`. (Task 4)
3. Chưa từng có lệnh mua, hoặc ngày mua rơi vào ngày nghỉ / trước dữ liệu giá → không có
   `my_habit`, không lỗi. (Task 1, Task 4)
4. Headline với số âm, 0, mẫu nhỏ (n < 30) vẫn qua bộ lọc câu chữ và mang cờ `small_sample`. (Task 2)
5. localStorage bị chặn (trình duyệt riêng tư) → màn Kiểm tra mã vẫn hiển thị, chỉ không có
   danh sách gần đây. (Task 9)

---

### Task 1: `stats.momentum` — tăng nóng và lệnh mua đuổi

**Files:**
- Create: `src/stats/momentum.py`
- Modify: `src/stats/__init__.py` (export), `src/stats/README.md` (thêm dòng bảng module)
- Test: `tests/stats/test_momentum.py`

**Interfaces:**
- Consumes: `PriceFrame` (`src/stats/frame.py`), `common.Unavailable`, `common.Period`,
  `common.percentile_rank`, `common.summary`, `report.SMALL_SAMPLE`.
- Produces:
  - `HOT_WINDOW = 20`, `HOT_PCT = 90.0`, `CHASE_HORIZON = 60`
  - `class MomentumReport(BaseModel)` (frozen): `ticker: str`, `period: Period`, `window: int`,
    `current_return: float`, `current_percentile: float` (0..1, `percentile_rank` trên lịch sử
    lợi nhuận `window` phiên ≤ as_of), `is_hot: bool` (current ≥ P`HOT_PCT`), `n_history: int`;
    `plain_summary()`, `detail_lines()`, `warnings()`.
  - `analyze_momentum(frame: PriceFrame, *, as_of: date | None = None, window: int = HOT_WINDOW, hot_pct: float = HOT_PCT) -> MomentumReport | Unavailable`
  - `class ChaseOutcome(BaseModel)` (frozen): `ticker: str`, `buy_date: date`, `ret: float`
    (close sau `horizon` phiên hoặc close cuối / close ngày mua − 1), `sessions: int`, `complete: bool` (`sessions == horizon`).
  - `chase_outcomes(frame: PriceFrame, buy_dates: Sequence[date], *, window: int = HOT_WINDOW, hot_pct: float = HOT_PCT, horizon: int = CHASE_HORIZON) -> list[ChaseOutcome]` — chỉ trả lệnh mua là "mua đuổi".

"Mua đuổi" tại ngày d: lợi nhuận `window` phiên kết thúc ở phiên giao dịch đầu tiên ≥ d (hoặc
chính d) ≥ P`hot_pct` của các lợi nhuận `window` phiên **tính đến d** (expanding, không nhìn tương
lai), cần ≥ `SMALL_SAMPLE` giá trị lịch sử. Ngày mua ngoài khoảng dữ liệu → bỏ qua.

- [ ] **Step 1: Viết test thất bại** trong `tests/stats/test_momentum.py` (dùng `tests/stats/factories.frame_from_closes`):
  - `test_hot_when_last_month_is_top_decile`: 300 phiên đi ngang ±0,5% rồi 20 phiên +1%/phiên → `is_hot is True`, `current_percentile >= 0.9`, `window == 20`.
  - `test_not_hot_on_flat_series`: chuỗi ±0,5% ngẫu nhiên seed cố định → `is_hot is False`.
  - `test_short_history_unavailable`: 40 phiên → `isinstance(result, Unavailable)`.
  - `test_as_of_ignores_future`: kết quả với `as_of` = ngày 300 bằng kết quả trên frame cắt tới ngày 300.
  - `test_chase_outcomes_only_hot_buys`: mua một lần ở giữa đoạn đi ngang và một lần ở cuối đoạn tăng nóng → trả đúng 1 `ChaseOutcome` với `buy_date` của lần sau.
  - `test_chase_outcome_incomplete_before_horizon`: lệnh mua đuổi cách cuối dữ liệu 10 phiên → `complete is False`, `sessions == 10`.
  - `test_chase_skips_dates_outside_data`: ngày trước phiên đầu và sau phiên cuối → `[]`, không raise.
  - `test_plain_summary_is_plain`: `assert_plain_summary(report.plain_summary())`.
- [ ] **Step 2: Chạy** `pytest tests/stats/test_momentum.py -v` → FAIL (ImportError).
- [ ] **Step 3: Cài đặt** `src/stats/momentum.py` theo Interfaces; lợi nhuận `window` phiên = `close.pct_change(window)`; P`hot_pct` bằng `np.percentile(..., method=PERCENTILE_METHOD)`.
- [ ] **Step 4: Chạy** `pytest tests/stats -q && PYTHONPATH=. lint-imports --no-cache` → PASS, contract `stats-pure` xanh.
- [ ] **Step 5: Commit** `feat(stats): momentum percentile and chase-buy outcomes`.

### Task 2: `stats.stories` — chọn và kể chuyện

**Files:**
- Create: `src/stats/stories.py`
- Modify: `src/stats/__init__.py`, `src/stats/README.md`
- Test: `tests/stats/test_stories.py`

**Interfaces:**
- Consumes: `MomentumReport`, `ChaseOutcome` (Task 1); `language.check_plain_language`; `report.SMALL_SAMPLE`; `_format` helpers.
- Produces:
  - `StoryKind = Literal["my_habit", "my_position", "hot_run", "deep_drop", "hard_exit", "cheap_dear", "wild", "basis", "calm", "no_history"]`
  - `class Precedent(BaseModel)`: `entry_date: date`, `ret: float`, `max_drawdown: float` (≤ 0).
  - `class StoryEvidence(BaseModel)`: `n: int`, `wins: int | None`, `last_date: date | None`, `worst_dip: float | None`, `small_sample: bool`.
  - `class Story(BaseModel)`: `kind: StoryKind`, `headline: str`, `evidence: StoryEvidence | None`, `personal: bool`, `numbers: dict[str, float | int | str | None]`.
  - `class BasisInput(BaseModel)`: `current: float`, `percentile: float` (0..1), `samples: int`.
  - `class StoryInputs(BaseModel)`: `subject: str` (mã hoặc "VN-Index"/"VN30"), `precedents: list[Precedent] = []`,
    `momentum: MomentumReport | None = None`, `drawdown: float | None = None`, `drawdown_percentile: float | None = None`,
    `pe_percentile: float | None = None`, `vol_regime: str | None = None`, `exit_sessions: int | None = None`,
    `held: bool = False`, `pnl: float | None = None`, `typical_drawdown: float | None = None`,
    `chases: list[ChaseOutcome] = []`, `basis: BasisInput | None = None`.
  - `PRIORITY: tuple[StoryKind, ...] = ("my_habit", "my_position", "hot_run", "deep_drop", "basis", "hard_exit", "cheap_dear", "wild")`
  - `build_stories(inp: StoryInputs, *, limit: int = 3) -> list[Story]`

Luật kích hoạt (hằng số module, builder có thể chỉnh, test dùng đúng các giá trị này):

| kind | Điều kiện | `evidence` |
|---|---|---|
| `my_habit` | `momentum.is_hot` và `len(chases) >= 3`; dùng 5 lệnh gần nhất | `n` = số lệnh dùng, `wins` = số `ret > 0`, `last_date` = buy_date mới nhất, `worst_dip` = min `ret` |
| `my_position` | `held` và `pnl < 0` và `typical_drawdown` có | tiền lệ |
| `hot_run` | `momentum.is_hot` | tiền lệ |
| `deep_drop` | `drawdown_percentile <= 0.10` | tiền lệ |
| `basis` | `basis.percentile <= 0.10` hoặc `>= 0.90` | `n = samples`, còn lại None |
| `hard_exit` | `held` và `exit_sessions >= 5` | tiền lệ |
| `cheap_dear` | `pe_percentile <= 0.20` hoặc `>= 0.80` | tiền lệ |
| `wild` | `vol_regime == "cao"` | tiền lệ |

"Tiền lệ" = `n = len(precedents)`, `wins = #ret>0`, `last_date = max(entry_date)`,
`worst_dip = min(max_drawdown)`, `small_sample = n < SMALL_SAMPLE`. Không có precedent → mọi kind
dùng "tiền lệ" bị bỏ. Nếu không kind nào kích hoạt: precedents rỗng và không có `basis` → một chuyện
`no_history` ("Chưa đủ lịch sử để so sánh"); ngược lại → một chuyện `calm` ("Không có gì khác thường
so với lịch sử của {subject}"), cả hai `evidence=None`. `personal=True` chỉ cho `my_habit`, `my_position`.
Headline: ≤ 120 ký tự, tầm thời gian bằng lời ("khoảng 3 tháng"), "xấu nhất" viết "có lần giảm thêm
tới X%" (không nói đã hồi). Câu chữ cụ thể để builder viết; chủ dự án duyệt qua ảnh ở PR4.
`numbers` chứa các số nguồn của chuyện (để "Xem số liệu" và gửi explain).

- [ ] **Step 1: Viết test thất bại** `tests/stats/test_stories.py` (dựng `StoryInputs` trực tiếp, `MomentumReport` dựng tay):
  - `test_priority_order_and_limit`: kích hoạt `wild`, `cheap_dear`, `hot_run`, `my_position` → `[s.kind for s in out] == ["my_position", "hot_run", "cheap_dear"]`.
  - `test_ticker_evidence_from_precedents`: 14 precedent, 9 `ret>0`, entry mới nhất 2023-03-15, min `max_drawdown` −0.12 → evidence `n==14, wins==9, last_date==date(2023,3,15), worst_dip==-0.12, small_sample is True`.
  - `test_my_habit_needs_hot_and_three_chases`: 2 chase + hot → không có `my_habit`; 6 chase + hot → `my_habit` với `evidence.n == 5`, `personal is True`; 6 chase + không hot → không có.
  - `test_calm_when_nothing_notable`: precedents có, không điều kiện nào → `[Story(kind="calm", evidence=None, ...)]`, độ dài 1.
  - `test_no_history_when_no_precedents`: precedents rỗng, momentum None → `kind == "no_history"`.
  - `test_basis_story_without_precedents`: chỉ `basis` percentile 0.95 → `kind == "basis"`, `evidence.n == samples`.
  - `test_all_headlines_plain` (parametrize mọi kind, gồm pnl âm, ret 0, n=1): `check_plain_language(s.headline)` không lỗi, `len(s.headline) <= 120`, không chứa "P90"/"percentile".
- [ ] **Step 2: Chạy** `pytest tests/stats/test_stories.py -v` → FAIL.
- [ ] **Step 3: Cài đặt** `src/stats/stories.py` theo bảng trên.
- [ ] **Step 4: Chạy** `pytest tests/stats -q && PYTHONPATH=. lint-imports --no-cache && mypy src/stats --ignore-missing-imports` → PASS.
- [ ] **Step 5: Commit** `feat(stats): precedent stories with plain-language templates`.

### Task 3: `market.StatsService.momentum` / `.chases`

**Files:**
- Modify: `src/market/stats_service.py` (sau `vol_regime`), `src/market/README.md`
- Test: `tests/market/test_stats_service.py`

**Interfaces:**
- Consumes: `analyze_momentum`, `chase_outcomes` (Task 1); `_frame`, `_cached`, `_end` sẵn có.
- Produces:
  - `async def momentum(self, ticker: str, *, as_of: date | None = None) -> MomentumReport | Unavailable` — cache key `("momentum", t, end)`.
  - `async def chases(self, ticker: str, buy_dates: Sequence[date], *, as_of: date | None = None) -> list[ChaseOutcome]` — cache key `("chases", t, tuple(sorted(set(buy_dates))), end)`; frame thiếu → `[]`.

- [ ] **Step 1: Viết test thất bại** theo mẫu fake candle source trong file test hiện có:
  `test_momentum_cached_per_day` (gọi 2 lần → nguồn nến bị gọi 1 lần), `test_chases_empty_without_prices` (nguồn trả rỗng → `[]`).
- [ ] **Step 2: Chạy** `pytest tests/market/test_stats_service.py -v` → FAIL.
- [ ] **Step 3: Cài đặt** hai phương thức theo mẫu `drawdown` (tính trong `asyncio.to_thread`).
- [ ] **Step 4: Chạy** `pytest tests/market tests/stats tests/characterization -q && ruff check src tests && PYTHONPATH=. lint-imports --no-cache` → PASS, golden không đổi.
- [ ] **Step 5: Commit** `feat(market): cached momentum and chase-buy stats`. **Mở PR1** (stats + market).

### Task 4: `readmodel.stories_query` + stories trong Danh mục và Chi tiết mã

**Files:**
- Create: `src/readmodel/stories_query.py`
- Modify: `src/readmodel/board_screen.py` (`BoardScreenQuery.__init__`, `run`, `screen_row`), `src/readmodel/ticker_screen.py` (`run`, thêm `watched`), `src/readmodel/README.md`
- Test: `tests/readmodel/test_stories_query.py`, `tests/readmodel/test_board_screen.py`, `tests/readmodel/test_ticker_screen.py`

**Interfaces:**
- Consumes: `StatsService.momentum/.chases/.drawdown/.vol_regime/.valuation/.liquidity`; `BaseRateReport`; `build_stories`, `StoryInputs`, `Precedent`, `Story` (Task 2); `MAIN_HORIZON`.
- Produces:
  - `precedents_from(report: Any | None) -> list[Precedent]` — từ `report.analogs` có `returns[MAIN_HORIZON]` và `max_drawdown[MAIN_HORIZON]`.
  - `async def buy_dates(session: AsyncSession, user_id: str) -> dict[str, tuple[date, ...]]` — `Trade.trade_type == TradeType.BUY`, `traded_at` đổi sang ngày ICT, ticker upper.
  - `class StoryLoader(stats_service)`:
    - `async def user_chases(self, buys: dict[str, tuple[date, ...]]) -> list[ChaseOutcome]` — gộp mọi mã, sắp theo `buy_date` giảm dần.
    - `async def stories(self, ticker: str, report: Any | None, *, held: bool, pnl: float | None, typical_drawdown: float | None, position_value: float | None, chases: list[ChaseOutcome]) -> list[dict[str, Any]]` — gather momentum/drawdown/valuation/vol_regime (+ liquidity khi `position_value`), `Unavailable` → None, rồi `[s.model_dump(mode="json") for s in build_stories(...)]`.
  - `BoardScreenQuery(session_factory, quote_service, baserate_service, stats_service: Any | None = None)`; mỗi row thêm `"stories": list[dict]` (rỗng khi không có `stats_service`).
  - `TickerScreenQuery.run` thêm `"stories"` và `"watched": bool` vào data.

Ghi chú: `drawdown_percentile` = `DrawdownReport.current_percentile` (thấp = sâu); `pe_percentile` = `fields["pe"].own.percentile` khi có; `exit_sessions` = `liquidity.exit.sessions`. `user_chases` tính một lần mỗi request rồi dùng cho mọi row.

- [ ] **Step 1: Viết test thất bại**:
  - `test_stories_query.py::test_precedents_from_analogs` (analog thiếu horizon 60 bị bỏ), `::test_buy_dates_ict_and_buy_only` (SQLite in-memory: BUY 2025-03-03T18:00Z → ngày ICT 2025-03-04; SELL bị bỏ), `::test_no_trades_no_chases` (`user_chases({}) == []`), `::test_unavailable_inputs_become_none` (fake stats trả `Unavailable` mọi hàm → stories là một chuyện `calm`/`no_history`, không raise).
  - `test_board_screen.py::test_rows_carry_stories` (fake stats service) và `::test_stories_failure_is_partial` (fake stats raise → `"stories" in partial`, rows vẫn đủ, `stories == []`).
  - `test_ticker_screen.py::test_ticker_stories_and_watched` và `::test_ticker_stats_failure_keeps_screen` (stats raise → quote/evidence vẫn có, `"stories" in partial`).
- [ ] **Step 2: Chạy** `pytest tests/readmodel -q -k "stories or board_screen or ticker_screen"` → FAIL.
- [ ] **Step 3: Cài đặt** theo Interfaces; lỗi bọc như panel tuỳ chọn hiện có (log `readmodel.<screen>.panel_failed`, `panel="stories"`, chỉ `error_type`).
- [ ] **Step 4: Chạy** `pytest tests/readmodel -q && PYTHONPATH=. lint-imports --no-cache` → PASS (`readmodel-read-only` xanh).
- [ ] **Step 5: Commit** `feat(readmodel): precedent stories on board and ticker screens`.

### Task 5: DTO `StoryOut` + wiring route

**Files:**
- Modify: `src/api/dto/v2/screens.py`, `src/api/routes/v2_screens.py` (`get_board_screen` nhận `stats_svc = Depends(get_optional_stats_service)`)
- Test: `tests/api/test_v2_routes.py`

**Interfaces:**
- Produces: `StoryEvidenceOut(_Out)`, `StoryOut(_Out)` khớp Task 2 (`kind: str`); `BoardRowOut.stories: list[StoryOut] = []`; `TickerScreenOut.stories: list[StoryOut] = []`, `TickerScreenOut.watched: bool = False`.

- [ ] **Step 1: Viết test thất bại**: `test_board_screen_has_stories_field`, `test_ticker_screen_has_stories_and_watched` (override dependency stats bằng fake, như các test v2 hiện có).
- [ ] **Step 2: Chạy** `pytest tests/api/test_v2_routes.py -v` → FAIL.
- [ ] **Step 3: Cài đặt** DTO + wiring.
- [ ] **Step 4: Chạy toàn bộ** `pytest -q && ruff format --check src tests && ruff check src tests && PYTHONPATH=. lint-imports --no-cache && mypy src/ --ignore-missing-imports` → PASS.
- [ ] **Step 5: Commit** `feat(api): expose stories on v2 board and ticker screens`. **Mở PR2.**

### Task 6: Stories cho Thị trường (VN-Index) và Phái sinh (VN30 + basis)

**Files:**
- Modify: `src/readmodel/market_screen.py` (`MarketScreenQuery` nhận `baserate_service`, `stats_service` tuỳ chọn; data thêm `"stories"`), `src/readmodel/derivatives_screen.py` (nhận `stats_service` tuỳ chọn; dùng lại report `vn30` + `basis_out`), `src/api/dto/v2/screens.py` (`MarketScreenOut.stories`, `DerivativesScreenOut.stories`), `src/api/routes/v2_screens.py`
- Test: `tests/readmodel/test_market_screen.py`, `tests/readmodel/test_derivatives_screen.py`, `tests/api/test_v2_routes.py`

**Interfaces:**
- Consumes: `StoryLoader.stories` (Task 4) với `held=False, pnl=None, chases=[]`; `BasisInput` (Task 2).
- Produces: `stories` ở cấp màn: Thị trường = `StoryLoader.stories("VNINDEX", baserate.analyze("VNINDEX"), ...)` với `subject="VN-Index"`; Phái sinh = stories cho `"VN30"` + `basis=BasisInput(current, percentile_of_current, samples)` khi có.

- [ ] **Step 1: Viết test thất bại**: `test_market_screen_stories`, `test_market_stories_failure_partial`, `test_derivatives_basis_story_at_extreme` (percentile 0.95 → có kind `basis`), `test_derivatives_no_stats_service_empty_stories`.
- [ ] **Step 2: Chạy** các file test trên → FAIL.
- [ ] **Step 3: Cài đặt.** Nếu `baserate.analyze("VNINDEX")` không hỗ trợ chỉ số, dừng lại và báo (không sửa `market` trong PR này).
- [ ] **Step 4: Chạy toàn bộ** lệnh kiểm tra như Task 5 Step 4 → PASS.
- [ ] **Step 5: Commit** `feat(readmodel): market and derivatives stories`. **Mở PR3.**

### Task 7: Điều hướng mới + màn Thêm

**Files:**
- Modify: `src/api/static/app/index.html` (thanh trên + `nav.bottom`, `brand` → `#/danh-muc`, sprite icon mới `i-dots-three`, `?v=`), `src/api/static/app/js/main.js` (routes `/kiem-tra`, `/them`; `nav` của `/hom-nay`, `/ke-hoach*`, `/thuat-ngu` → `/them`; route mặc định `/danh-muc`)
- Create: `src/api/static/app/js/screens/more/index.js`, `src/api/static/app/js/screens/more/view.js`
- Test: `src/api/static/app/tests/shell.test.js`, `src/api/static/app/tests/more.test.js`, `icons.test.js` nếu kiểm sprite

**Interfaces:**
- Produces: `MORE_LINKS = [{href:'#/hom-nay', label:'Hôm nay'}, {href:'#/ke-hoach', label:'Kế hoạch'}, {href:'#/ke-hoach/nhat-ky', label:'Nhật ký & Kiểm chứng'}, {href:'#/thuat-ngu', label:'Thuật ngữ'}]`; `moreView(): TemplateResult`.
- Nav (cả hai thanh, đúng thứ tự): Danh mục `#/danh-muc` · Kiểm tra mã `#/kiem-tra` · Thị trường `#/thi-truong` · Phái sinh `#/phai-sinh` · Thêm `#/them`.

- [ ] **Step 1: Viết test thất bại**: `shell.test.js` — 5 liên kết nav đúng thứ tự/nhãn, hash rỗng → `/danh-muc`; `more.test.js` — `moreView()` render đủ 4 liên kết.
- [ ] **Step 2: Chạy** `node --test src/api/static/app/tests/*.test.js` → FAIL.
- [ ] **Step 3: Cài đặt.** Route `/kiem-tra` tạm trỏ màn rỗng đến Task 9.
- [ ] **Step 4: Chạy** lại node test → PASS.
- [ ] **Step 5: Commit** `feat(app): five-item nav with Kiểm tra mã and Thêm`.

### Task 8: Component `story-card`

**Files:**
- Create: `src/api/static/app/js/components/story-card.js`, `src/api/static/app/css/components/story.css` (đăng ký trong bundle theo `stock-ui`)
- Modify: `purgecss_safelist.json` (`story--<kind>` nếu sinh động)
- Test: `src/api/static/app/tests/story-card.test.js`

**Interfaces:**
- Consumes: `StoryOut` JSON (Task 5); `explainSlot(kind, numbers)` từ `components/explain.js`; `format.js`.
- Produces:
  - `evidenceLine(ev): string` — vd `"14 lần · gần nhất 3/2023 · có lần giảm thêm tới 12%"`, thêm `" · ít tiền lệ"` khi `small_sample`; `""` khi `ev` null.
  - `storyCard(story, { compact = false } = {}): TemplateResult` — headline + evidenceLine; nhãn "Chuyện của anh/chị" khi `personal`; khi không compact: "Xem số liệu" (`<details>` liệt kê `numbers`) và `explainSlot('story', story.numbers)` làm "Kể kỹ hơn".
  - `storyList(stories): TemplateResult` — `<ul>` các `storyCard`; rỗng → không render gì.

- [ ] **Step 1: Viết test thất bại**: `evidenceLine` với số liệu ví dụ trên ra đúng chuỗi; mẫu nhỏ có "ít tiền lệ"; `calm` không có dòng bằng chứng; `compact` không có nút explain; headline có `<script>` được escape.
- [ ] **Step 2: Chạy** node test → FAIL.
- [ ] **Step 3: Cài đặt**; `python build_bundle.py --target app`.
- [ ] **Step 4: Chạy** node test → PASS.
- [ ] **Step 5: Commit** `feat(app): story card component`.

### Task 9: Màn Kiểm tra mã + stories ở Chi tiết mã

**Files:**
- Create: `src/api/static/app/js/screens/check/index.js`, `.../check/view.js`
- Modify: `src/api/static/app/js/screens/ticker/view.js` (`tickerView`: `storyList(data.stories)` ngay dưới `headerView`; nút "Theo dõi mã này" khi `!data.watched && !data.position`, mở `board/watch-dialog.js`), `src/api/static/app/js/screens/ticker/index.js` (thông điệp đang tải), `main.js`
- Test: `src/api/static/app/tests/check.test.js`, `src/api/static/app/tests/ticker.test.js`

**Interfaces:**
- Produces: `RECENT_KEY = 'kiem-tra.recent'`, `RECENT_MAX = 8`; `readRecent(storage = localStorage): string[]`, `pushRecent(ticker, storage = localStorage): string[]` (mới nhất đầu, không trùng, cắt `RECENT_MAX`; mọi truy cập trong try/catch, lỗi → `[]`); `checkView(recent): TemplateResult` (ô `mountSearchBox` lớn, danh sách gần đây là liên kết `#/ma/X`).
- Copy đang tải ở Chi tiết mã: "Đang tải lịch sử giá lần đầu, có thể mất chừng 10–20 giây." (không đếm ngược); lỗi 404: "Không tìm thấy mã".

- [ ] **Step 1: Viết test thất bại**: `pushRecent` dedupe + cắt 8; storage ném lỗi → `readRecent()` trả `[]`, `checkView([])` vẫn render ô nhập; `tickerView` có khối stories trước biểu đồ; nút "Theo dõi mã này" chỉ khi chưa theo dõi và chưa nắm.
- [ ] **Step 2: Chạy** node test → FAIL.
- [ ] **Step 3: Cài đặt**; chọn mã → `pushRecent` rồi `navigate('/ma/X')`.
- [ ] **Step 4: Chạy** node test → PASS.
- [ ] **Step 5: Commit** `feat(app): Kiểm tra mã screen and stories on ticker detail`.

### Task 10: Danh mục dạng thẻ chuyện + Thị trường / Phái sinh + kiểm tra giao màn

**Files:**
- Modify: `src/api/static/app/js/screens/board/view.js` (`boardView`: danh sách thẻ — ticker, giá, P&L màu VN có dấu, `storyCard(row.stories[0], {compact:true})`, liên kết `#/ma/X`; bảng số cũ `boardTable` giữ sau nút "Xem bảng số" chỉ hiện ≥ 1180 px), `screens/market/view.js`, `screens/derivatives/view.js` (`storyList(data.stories)` đầu màn), `index.html` `?v=`
- Test: `board.test.js`, `market.test.js`, `derivatives.test.js`

- [ ] **Step 1: Viết test thất bại**: thẻ Danh mục hiển thị headline chuyện đầu tiên và `evidenceLine`; row không có stories vẫn render; P&L âm có dấu `−`; market/derivatives render stories khi có, không render khi rỗng.
- [ ] **Step 2: Chạy** node test → FAIL.
- [ ] **Step 3: Cài đặt**; `python build_bundle.py --target app`; tăng `?v=`.
- [ ] **Step 4: Chạy** `node --test src/api/static/app/tests/*.test.js` → PASS.
- [ ] **Step 5: Kiểm tra giao màn** theo `stock-ui` (Playwright, `uvicorn src.api.app:app --port 8000` với dữ liệu mẫu): Danh mục, Kiểm tra mã, Chi tiết mã, Thị trường, Phái sinh, Thêm ở 390 px và 1440 px, sáng + tối, bàn phím, reduced-motion, trạng thái đang tải/rỗng/lỗi. Ảnh 390 px của Danh mục và Chi tiết mã đính kèm PR để chủ dự án duyệt câu chữ.
- [ ] **Step 6: Commit** `feat(app): story cards on board, market and derivatives`. **Mở PR4.**
