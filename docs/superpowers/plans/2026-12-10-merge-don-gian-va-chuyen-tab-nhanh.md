# Merge tối giản + chuyển tab nhanh — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** CI không còn chặn PR (giống Infra-Cap-Ops), và quay lại một tab đã xem hiện dữ liệu ngay, nhờ cache ở trình duyệt + cache 30–60 giây ở máy chủ.

**Architecture:**
- **Merge:** xoá `pr-check.yml`; `ci.yml` chỉ chạy khi push lên `main` hoặc chạy tay; tài liệu đổi sang luật "mỗi việc một PR, chạy test trước PR".
- **Máy chủ:** một helper readmodel `cached_screen` bọc 6 route `/api/v2/screens/*`, dùng `DashboardTTLCache` sẵn có. Chỉ cache kết quả không `partial`. Cache bị xoá qua `invalidate_after_commit`.
- **Trình duyệt:** `core/screen-cache.js` (Map trong bộ nhớ). `createStore` nhận `cacheKey` để hiện ngay dữ liệu đã nhớ rồi làm mới ngầm; mọi request ghi thành công thì xoá cache.

**Tech Stack:** Python 3.12 / FastAPI; vanilla ES modules + `node --test`.

**Spec:** `docs/superpowers/specs/2026-12-10-merge-don-gian-va-chuyen-tab-nhanh-design.md`

## Global Constraints

- Không đổi golden `tests/characterization`, không thêm dependency.
- Route mới / đổi vẫn dưới router `require_api_access`; không trả `str(exc)`.
- TTL máy chủ: 60 giây cho `board`, `ticker`, `market`, `today`, `plans`; 30 giây cho `derivatives`.
- Không dùng localStorage cho cache màn; cache sống trong phiên tab.
- Tăng `?v=` khi đổi JS (hiện `?v=34`).
- Commit kết thúc bằng hai dòng attribution của phiên.
- Chia PR: **PR A** = Task 1 (CI + tài liệu); **PR B** = Task 2 + 3 (cache). Luật 2 segment đã bỏ ở PR A.

## Review Focus

1. Kết quả có `partial` (thiếu panel do lỗi tạm thời) không được cache, để lần sau còn tính lại đủ. (Task 2)
2. Sau khi mua/bán, sửa watchlist hay ghi quyết định, mở lại Danh mục không được hiện số cũ, ở cả máy chủ lẫn trình duyệt. (Task 2, Task 3)
3. Hai user / hai ticker không bao giờ dùng chung một mục cache. (Task 2)
4. Làm mới ngầm thất bại (mất mạng) thì vẫn giữ dữ liệu đã hiện, không thay bằng màn lỗi. (Task 3)
5. Rời màn trong lúc đang làm mới ngầm thì không vẽ đè lên màn khác (abort như hiện có). (Task 3)

---

### Task 1: Quy trình merge tối giản

**Files:**
- Delete: `.github/workflows/pr-check.yml`
- Modify: `.github/workflows/ci.yml:3-8` (khối `on:`), `CLAUDE.md:45`, `README.md:76`, `.claude/skills/stock-backend/SKILL.md:33`, `.github/PULL_REQUEST_TEMPLATE.md` (mục Segment, checklist dòng 20, mục Boundary justification 27-29)

- [ ] **Step 1:** `ci.yml` `on:` thành `push: branches: [main]` + `workflow_dispatch:`; bỏ `pull_request` và các nhánh `feat/**` / `fix/**` / `chore/**`. Comment một dòng: CI báo sau merge, không chặn PR (quyết định chủ dự án 10/12/2026).
- [ ] **Step 2:** Thay dòng `CLAUDE.md:45` bằng: `- **Mỗi việc một PR.** Trước khi tạo PR chạy \`pytest\` (gồm characterization), \`ruff check src tests\`, \`PYTHONPATH=. lint-imports --no-cache\`, và \`node --test src/api/static/app/tests/*.test.js\` nếu chạm giao diện. CI chỉ chạy sau khi vào \`main\` và không chặn merge.` Sửa tương tự `README.md:76` và `stock-backend/SKILL.md:33` (bỏ luật 2 segment và "không trộn UI").
- [ ] **Step 3:** PR template: bỏ mục "Segment(s) affected", dòng checklist "≤ 2 segments" và mục "Boundary justification"; thêm dòng checklist `node --test` (nếu chạm UI).
- [ ] **Step 4: Kiểm tra:** `grep -rn "2 segment\|pr-check" CLAUDE.md README.md .claude/skills .github docs/architecture` không còn kết quả; `python -c "import yaml,sys;yaml.safe_load(open('.github/workflows/ci.yml'))"` không lỗi.
- [ ] **Step 5: Commit** `chore(ci): CI reports after merge only; drop the 2-segment PR rule`. **Mở PR A.**

### Task 2: Cache màn ở máy chủ

**Files:**
- Create: `src/readmodel/screen_cache.py`
- Modify: `src/readmodel/cache_subscriber.py:76` (`THESIS_VIEW_NAMESPACES`), `src/api/routes/v2_screens.py` (6 route), `src/readmodel/README.md`
- Test: `tests/readmodel/test_screen_cache.py`, `tests/api/test_v2_routes.py`

**Interfaces:**
- Produces:
  - `SCREEN_TTL: dict[str, int] = {"screen_board": 60, "screen_ticker": 60, "screen_market": 60, "screen_today": 60, "screen_plans": 60, "screen_derivatives": 30}`
  - `SCREEN_NAMESPACES: tuple[str, ...] = tuple(SCREEN_TTL)`
  - `async def cached_screen(namespace: str, user_id: str, compute: Callable[[], Awaitable[tuple[dict[str, Any], list[str]]]], *, extra: str = "") -> tuple[dict[str, Any], list[str]]`: trả mục cache nếu còn hạn. Nếu không, gọi `compute()` và chỉ `set` khi `partial == []`, TTL lấy từ `SCREEN_TTL[namespace]`. Dùng `get_cache()` của `cache_subscriber`. Giá trị trả ra là bản sao nông (`dict(data)`) để route có thể gắn thêm field mà không sửa mục đã cache.
- `THESIS_VIEW_NAMESPACES` thêm `*SCREEN_NAMESPACES` (import từ `screen_cache`), để mọi `invalidate_after_commit` (portfolio, decisions, theses, plans) xoá luôn cache màn. Watchlist đang gọi với `namespaces=None`, tức xoá tất cả, nên đã đủ.
- Route: bọc `Query(...).run(...)` trong `cached_screen`. `extra`:
  - ticker: `ticker.upper()`;
  - today: `phase or ""`;
  - board: `str(today)`, để qua ngày thì không dùng lại cache.
  - Ở ticker, `data["name"]` và `data["exchange"]` vẫn gắn sau, trên bản sao.

- [ ] **Step 1: Viết test thất bại** `tests/readmodel/test_screen_cache.py`:
  - `test_hit_skips_compute`: gọi 2 lần với cùng khoá, `compute` đếm số lần chạy, kết quả == 1.
  - `test_partial_not_cached`: lần 1 `compute` trả `({}, ["quotes"])`, lần 2 gọi lại `compute`, kết quả == 2.
  - `test_keys_isolated`: `("screen_ticker", "u1", extra="FPT")` không trả dữ liệu của `extra="HPG"` hay của user `"u2"`.
  - `test_invalidate_user_views_evicts_screens`: sau `invalidate_user_views("u1")` (namespaces mặc định), `compute` chạy lại.
  - `test_returned_copy_is_safe`: sửa dict được trả về không làm đổi lần đọc sau.
  - Fixture xoá cache (`get_cache().invalidate_user(...)`) trước mỗi test.
- [ ] **Step 2: Chạy** `pytest tests/readmodel/test_screen_cache.py -q` → FAIL (ImportError).
- [ ] **Step 3: Cài đặt** `screen_cache.py`, đổi `THESIS_VIEW_NAMESPACES`, bọc 6 route.
- [ ] **Step 4: Test route** trong `tests/api/test_v2_routes.py`:
  - `test_board_screen_cached_until_trade`: gọi `/api/v2/screens/board` 2 lần → `BoardScreenQuery.run` chạy 1 lần (đếm bằng monkeypatch).
  - Sau `POST /api/v1/portfolio/buy` (hoặc route mua hiện có trong test) → lần gọi tiếp chạy lại.
- [ ] **Step 5: Chạy** `pytest -q && ruff check src tests && PYTHONPATH=. lint-imports --no-cache` → PASS, golden không đổi.
- [ ] **Step 6: Commit** `perf(readmodel): 30–60 s cache for v2 screens, evicted on writes`.

### Task 3: Nhớ màn ở trình duyệt (stale-while-revalidate)

**Files:**
- Create: `src/api/static/app/js/core/screen-cache.js`
- Modify: `src/api/static/app/js/core/store.js`, `src/api/static/app/js/core/api.js:31-60` (`request`), 6 tệp `js/screens/{board,ticker,market,derivatives,today,plans}/index.js` (truyền `cacheKey` = URL đang gọi), `src/api/static/app/index.html` (`?v=35`)
- Test: `src/api/static/app/tests/core.test.js`

**Interfaces:**
- `screen-cache.js`:
  - `recall(key: string): any | undefined`
  - `remember(key: string, data: any): void`
  - `forget(): void` (xoá hết)
  - `MAX_ENTRIES = 30`, bỏ mục cũ nhất khi vượt.
- `createStore(loader, { isEmpty, cacheKey } = {})`:
  - Khi `load()` mà `cacheKey` có trong `recall`: phát ngay `{status: 'ready' | 'empty', data: cached, error: null, refreshing: true}`, **không** phát `loading`. Sau đó gọi loader:
    - thành công → `remember` rồi phát `{status, data, error: null, refreshing: false}`;
    - lỗi → giữ `data` cũ và phát `{..., refreshing: false}`, không chuyển sang `error`.
  - Không có cache thì hành vi như hiện tại, kèm `remember` khi thành công.
  - `cacheKey` có thể là hàm `(params) => string`.
- `api.js` `request`: request không phải GET mà trả `res.ok` thì gọi `forget()` trước khi trả kết quả.

- [ ] **Step 1: Viết test thất bại** trong `core.test.js`:
  - `store shows cached data immediately then refreshes`: load lần 1 với loader trả `{v:1}`. Store thứ hai cùng `cacheKey`, loader trả `{v:2}` sau một promise. Trạng thái phát đầu tiên là `ready` với `{v:1}` và `refreshing: true`; trạng thái cuối là `{v:2}` với `refreshing: false`; không có trạng thái `loading` nào.
  - `background refresh error keeps cached data`: loader thứ hai reject, trạng thái cuối vẫn `ready` với `{v:1}`.
  - `write request clears screen cache`: `remember('k', 1)`; `request('/x', {method:'POST', body:{}, fetchImpl: ok})` → `recall('k') === undefined`. Một POST lỗi (500) thì không xoá.
  - `screen cache evicts beyond MAX_ENTRIES`.
- [ ] **Step 2: Chạy** `node --test src/api/static/app/tests/core.test.js` → FAIL.
- [ ] **Step 3: Cài đặt** `screen-cache.js`, `store.js`, `api.js`, rồi truyền `cacheKey` ở 6 màn. Ticker và today dùng chính URL có tham số làm khoá.
- [ ] **Step 4: Chạy** `node --test src/api/static/app/tests/*.test.js` → PASS. Tăng `?v=35`.
- [ ] **Step 5: Kiểm tra tay bằng Playwright** (Chromium cài sẵn, `uvicorn src.api.app:app --port 8000` + dữ liệu mẫu như skill `stock-ui`):
  - mở Danh mục → Thị trường → quay lại Danh mục;
  - đo thời gian tới khi thẻ đầu tiên hiện ở lần quay lại (mục tiêu < 100 ms);
  - đo thời gian API lần hai (mục tiêu < 50 ms).
  - Ghi số đo vào mô tả PR.
- [ ] **Step 6: Commit** `perf(app): show the last screen data instantly, refresh in the background`. **Mở PR B** (Task 2 + 3).
