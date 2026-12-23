# CLAUDE.md — stock-agent

Công cụ ra quyết định cho danh mục & watchlist cổ phiếu Việt Nam, một người dùng, dựa trên thống
kê tiền lệ. **Không dự báo.** AI chỉ diễn giải các con số đã tính. Đọc `README.md` trước, sau đó
đọc `docs/refactor-plan-2026-11-15.md` để biết đang ở giai đoạn nào của đợt tái cấu trúc.

## Stack

- Python 3.12 · FastAPI · Pydantic v2 · SQLAlchemy async · Alembic · discord.py 2 · structlog.
- PostgreSQL ở production; test chạy SQLite in-memory.
- AI: Perplexity, chỉ gọi qua `src/ai/client.py` → `src/ai/agents/*`.
- Frontend: vanilla JS (ES modules), không có framework hay build tool JS.
  - `src/api/static/app/`: giao diện mới, mount tại `/app`.
  - Dashboard cũ đã gỡ; `/dashboard` chuyển hướng 308 sang `/app`, đăng nhập ở `/app/login`.

## Lệnh

```bash
pip install -e ".[dev]" aiosqlite
pytest                                          # toàn bộ test (gồm characterization)
pytest tests/characterization                   # khoá kết quả tính toán
TEST_ON_POSTGRES=1 DATABASE_URL=postgresql+asyncpg://…/db_tam TEST_PG_URL=… \
  pytest tests/characterization tests/readmodel/test_savepoint_sources.py   # như job CI Postgres
ruff format --check src tests && ruff check src tests
PYTHONPATH=. lint-imports --no-cache            # contract blocking
mypy src/ --ignore-missing-imports
node --test src/api/static/app/tests/*.test.js  # JS core
python build_bundle.py --target app             # CSS giao diện mới (app.bundle.css)
alembic upgrade head / alembic downgrade -1 / alembic check
uvicorn src.api.app:app --reload --port 8000    # API + /app
python -m src.bot                               # Discord bot + scheduler
```

## Ranh giới module (bất biến)

Đây là modular monolith; segment nằm trong `src/<segment>/`, mỗi segment có README riêng.

- **Adapter mỏng:** `api` và `bot` chỉ validate, gọi service, rồi trả về DTO hoặc embed.
  - Không chứa luật nghiệp vụ.
  - Không import `*.repository` hay `*.models`.
- **Đọc cho giao diện** nằm ở `readmodel` (chỉ đọc). Mỗi màn hình có một query tổng hợp.
- **AI:** `ai` không chứa luật thesis/watchlist/portfolio. Chỉ `ai/agents` được gọi `ai/client`.
- **platform không import segment nghiệp vụ.** Thứ gì cần segment (vd lịch giao dịch) thì được
  inject vào. Ngoại lệ duy nhất là `platform/bootstrap`.
- **Mỗi việc một PR.** Trước khi tạo PR chạy `pytest` (gồm characterization), `ruff check src tests`, `PYTHONPATH=. lint-imports --no-cache`, và `node --test src/api/static/app/tests/*.test.js` nếu chạm giao diện. CI chỉ chạy sau khi vào `main` và không chặn merge.
- **Contract:**
  - `.importlinter` chặn merge: 11 contract, gồm `stats-pure` (`src/stats` thuần tính toán, không
    import segment nào), `glossary-independent` (`src/glossary` chỉ dùng `platform` và
    `stats.language`) và 4 contract ownership của Giai đoạn 2
    (adapters-no-repository, ai-no-domain, portfolio-independent, readmodel-read-only).
  - Không thêm `ignore_imports` để “làm xanh”.

## Kết quả tính toán

- `tests/characterization/` khoá **chính xác tuyệt đối** output của baserate, chỉ báo, P&L/VWAP,
  ký quỹ, basis, hedge, deriv-sim, đèn kế hoạch, scoring và board.
- Đổi golden (`UPDATE_GOLDEN=1`) nghĩa là đổi hành vi, phải được chủ dự án duyệt.
- Chuyển tiền/giá sang Decimal (Q4) đã **hoãn**: giữ nguyên `Float` cho tới khi được duyệt riêng.

## Sự kiện, job, side effect

- **Event mô tả thay đổi đã ghi DB** → `publish_after_commit(session, event)`. Không publish
  trước `commit()`.
- **Bảng ai phát / ai nghe:** `docs/architecture/events.md`. Cập nhật bảng này trong cùng PR khi
  thêm event.
- **Job định kỳ:**
  - Bọc bằng `@guarded(JobSpec(...))` (`src/platform/scheduling.py`): lịch giao dịch VN, sổ
    `job_runs`, chạy bù, không raise.
  - Logic đặt ở `src/<segment>/jobs.py`; `bot/scheduler.py` chỉ đăng ký giờ.
- **AI:** qua `AIClient`, có timeout, retry 429/5xx (theo Retry-After), circuit breaker, ngân sách
  ngày, log `ai.call`.
  - Không retry khi timeout.
  - Cache chỉ cho agent theo lịch hoặc explain (`cache_ttl`), không bao giờ cho pretrade.

## Bảo mật

- **API:** `require_api_access`, bằng cookie HttpOnly từ `/api/auth/login`, header
  `X-API-Key`, hoặc JWT Cloudflare Access đã kiểm chữ ký (`src/api/cf_access.py`, khi đặt
  `CF_ACCESS_*`).
  - `{user_id}` trong URL phải bằng `OWNER_USER_ID`.
  - Route mới phải nằm dưới router có `dependencies=[Depends(require_api_access)]`.
- **Discord:** `OwnerOnlyTree` / `OwnerOnlyView` / `is_owner`. Reaction từ người khác bị bỏ qua.
- **Lỗi 5xx:** `hide_exc(exc, "<thông điệp tiếng Việt>")`. Không bao giờ trả `str(exc)` cho
  client.
- **Không log token Discord / API key.** `redact_secrets` là lưới an toàn, không phải giấy phép.
- **Frontend escape:**
  - Giao diện mới: chỉ dùng `html```  + `render()` từ `app/js/core/escape.js`; CI cấm `innerHTML`
    ở chỗ khác.
- **CSP** (`src/api/security_headers.py`): script inline duy nhất (theme bootstrap) được whitelist
  bằng hash tính lúc khởi động. Không thêm `onclick=` hay `<script>` inline.

## Design (giao diện mới)

- **Nguồn sự thật:** `design-system/stock-agent/MASTER.md`. Override theo màn ở
  `design-system/stock-agent/pages/<màn>.md`. Hướng đã chọn: **C · Bằng chứng trước**.
- **Quy ước màu giá VN:** xanh tăng, đỏ giảm, vàng tham chiếu, tím trần, cyan sàn.
  - Token `--up --down --ref --ceil --floor`, đạt AA ở cả hai theme.
  - **Luôn kèm** dấu `+`/`−`, mũi tên hoặc chữ (trần/sàn).
- **Bình tĩnh:** không nhấp nháy, không đếm ngược, không gamification. Số đợt tiền lệ và độ tin
  cậy luôn đi cùng xác suất.
- **Tiếng Việt có dấu trên giao diện và Discord; code + comment tiếng Anh.** Riêng **thuật ngữ
  chứng khoán dùng tiếng Anh chuẩn quốc tế** theo `docs/glossary.md` (Entry, Stop-loss, P&L,
  Base rate…), áp dụng cả `/app`, nhãn backend, Discord và văn bản AI.
- **Cấu trúc:** `css/` (tokens → base → components → screens) · `js/core` · `js/components` ·
  `js/charts` · `js/screens/<màn>`. Mỗi màn có một store và một lệnh gọi `/api/v2/screens/*`.
- **Class sinh động** (nối chuỗi từ dữ liệu) phải thêm vào `purgecss_safelist.json`. Tăng `?v=`
  khi đổi JS/CSS.
- **Checklist giao một màn:** MASTER.md §7 (sáng + tối, 1440 + 390 px, bàn phím, reduced-motion,
  trạng thái đang tải / rỗng / lỗi).

## Thứ tự ưu tiên skill

1. Bảo mật và đúng kết quả: `backend-design:security-discipline`, characterization test.
2. Backend: `backend-design:*` (boring-by-default cho mọi thứ mới; migration-safety cho Alembic;
   idempotency-and-side-effects cho job/event/Discord/AI).
3. Frontend: `modern-web-guidance` **trước tiên** cho HTML/CSS/JS → `ui-ux-pro-max` (10 nhóm quy
   tắc) → `dataviz` cho biểu đồ → `frontend-design` / `design-skills:*`.
4. Thêm dependency mới: phải nêu lợi ích + đánh đổi và chờ chủ dự án duyệt.
