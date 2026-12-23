# stock-agent

**Công cụ ra quyết định cho danh mục và watchlist cổ phiếu Việt Nam, dựa trên thống kê.**

Không dự báo. Hệ thống quan sát trạng thái hiện tại của từng mã, đối chiếu với các lần
**chính mã đó** từng ở trạng thái tương tự, rồi cho biết sau 60 phiên (~3 tháng, tầm chính)
và 20 phiên (~1 tháng) kết quả ra sao: xác suất lãi, lãi/lỗ trung vị, mức sụt thường gặp,
số đợt làm bằng chứng. AI chỉ làm người diễn giải các con số đã tính — không tự chấm điểm,
không đoán giá.

---

## Tính năng chính

### Bảng Danh mục & Watchlist
- Mỗi mã: giá, lãi/lỗ, tỉ trọng; trạng thái hiện tại (định giá, xu hướng, độ nóng,
  dòng tiền, tăng trưởng lợi nhuận); xác suất lãi sau 60 phiên (tầm chính) và 20 phiên so
  với mức nền của mã;
  độ tin cậy theo số đợt độc lập; gợi ý *nghiêng mua / nghiêng tránh / trung tính*.
- Cảnh báo khi mức lỗ hiện tại sâu hơn mức sụt thường gặp của các tiền lệ.

### Kế hoạch nắm giữ
- 4 câu hỏi: vì sao mua (chọn các "điều tôi tin" hệ thống tự kiểm được bằng số liệu),
  sai ở đâu thì bán, mục tiêu, khi nào xem lại — có gợi ý mức từ tiền lệ của mã.
- Đèn xanh / vàng / đỏ tự kiểm sau mỗi phiên (15:30 ICT) kèm lý do bằng lời thường;
  nút "Giải thích" để AI diễn giải khi cần.

### Phái sinh VN30F
- Sổ vị thế Long/Short: lãi/lỗ, ký quỹ, ngày đáo hạn, nhắc roll.
- Phòng hộ danh mục theo beta, basis & thống kê basis, tiền lệ của VN30.

### Briefing & nhật ký quyết định
- Morning brief / EOD brief trên Discord.
- `/pretrade`, nhật ký quyết định và replay để học từ quyết định cũ.

### Dữ liệu thị trường
- Nến ngày lưu DB (chỉ tải phần thiếu), giá đóng cửa đối soát theo giờ chốt của từng sàn.
- Mỗi nguồn API của CTCK đi qua giới hạn tốc độ + tạm nghỉ khi bị 429/403; chỉ gọi cho
  các mã trong danh mục ∪ watchlist.

---

## Kiến trúc

### Modular Monolith — Bounded Contexts

```
src/
├── ai/          # AI client, prompt packs, agents, schemas
├── api/         # FastAPI routes, DTOs, response models
├── bot/         # Discord runtime, command handlers, schedulers
├── briefing/    # Morning brief, EOD brief, narrative generation
├── glossary/    # Thuật ngữ cho người mới: định nghĩa 1 câu, đề xuất AI chờ duyệt, cấp độ
├── market/      # Quotes, OHLCV, technical context, market adapters
├── platform/    # Config, DB, logging, bootstrap, event bus
├── portfolio/   # Holdings, exposure, performance context
├── readmodel/   # Dashboard projections, bảng danh mục & watchlist
├── thesis/      # Thesis lifecycle, assumptions, catalysts, review, scoring
└── watchlist/   # Watchlist service, scans, alerts, reminders
```

Ngoài ra còn `core/` (định tuyến `UserActionEvent` sang segment sở hữu). Mỗi segment có
README riêng trong `src/<segment>/README.md`; tài liệu kiến trúc (event, outbox, ADR) ở
`docs/architecture/README.md`.

### Ownership rules (bất biến)
- **bot** và **api** là adapter mỏng — chỉ validate, gọi service/readmodel, trả DTO hoặc embed;
  không import `*.repository` hay `*.models`
- **thesis rule** → thuộc thesis, không để trong bot/scheduler
- **watchlist rule** → thuộc watchlist, không để trong AI agent
- **read/query concern** → đưa sang readmodel (chỉ đọc, service được inject)
- **prompt/schema concern** → giữ trong ai; ngữ cảnh domain vào ai qua port (`ai/context_ports.py`)
- Job định kỳ: logic ở `src/<segment>/jobs.py`, `bot/scheduler.py` chỉ đăng ký giờ
- Side effect ra ngoài (Discord, AI tốn tiền) chuyển dần sang bảng `outbox`, ghi cùng transaction
- `.importlinter` có 11 contract, tất cả chặn merge (`PYTHONPATH=. lint-imports --no-cache`)
- Mỗi việc một PR; trước khi tạo PR chạy `pytest`, `ruff check`, `lint-imports` (và `node --test` nếu chạm giao diện). CI chạy sau khi vào `main`, không chặn merge

Hướng dẫn làm việc cho agent: skill dự án `.claude/skills/stock-backend/` và
`.claude/skills/stock-ui/`.

### Tech stack

| Layer | Công nghệ |
|-------|----------|
| API | FastAPI · Pydantic v2 · uvicorn |
| Bot | discord.py v2 · discord.ext.tasks |
| AI | Perplexity API (OpenAI-compatible) |
| DB | SQLAlchemy async · Alembic migrations |
| Runtime | Python 3.12 · Docker Compose · uvloop |
| DB | PostgreSQL (`asyncpg`); test dùng SQLite in-memory |

---

## Cài đặt

### Yêu cầu
- Docker & Docker Compose
- Discord Bot Token (cần quyền `applications.commands`, `bot`)
- Perplexity API Key

### 1. Clone và cấu hình

```bash
git clone https://github.com/luongminhphu/stock-agent.git
cd stock-agent
cp .env.example .env
```

Mở `.env` và điền các biến bắt buộc:

```env
DISCORD_TOKEN=your-discord-bot-token
PERPLEXITY_API_KEY=pplx-xxxxxxxx
OWNER_USER_ID=your-discord-user-id
```

`OWNER_USER_ID` là bắt buộc với bot: bot **từ chối mặc định**. Bỏ trống thì không ai dùng được
lệnh, nút hay reaction (bot ghi log `bot.access.owner_not_configured` khi khởi động).

### 2. Chạy với Docker Compose

```bash
docker compose up -d
docker compose logs -f
```

Service `migrate` chạy `alembic upgrade heads` một lần rồi thoát; `api` và `bot` chỉ khởi động
khi migrate thành công. Sau khi bot online, kiểm tra `/health` trong Discord. Giao diện web ở
`http://127.0.0.1:8000/app` (cổng chỉ mở trên loopback).

### 3. Chạy local (không Docker)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]" aiosqlite

# Chạy DB migrations
alembic upgrade head

# Chạy API + giao diện /app
uvicorn src.api.app:app --reload --port 8000

# Chạy bot (terminal khác)
python -m src.bot
```

### Giao diện web

- Chỉ còn giao diện `/app` (vanilla JS, không build tool JS). Dashboard cũ đã gỡ:
  `/dashboard` và `/dashboard/login` chuyển hướng 308 sang `/app` và `/app/login`.
- Đăng nhập ở `/app/login` bằng `DASHBOARD_API_KEY` → cookie HttpOnly. Script gọi API gửi header
  `X-API-Key`. Khi `DASHBOARD_API_KEY` trống, chỉ client loopback (127.0.0.1/::1) vào được.
- Hoặc đăng nhập qua **Cloudflare Access** (Google, passkey của tài khoản Google…): đặt
  `CF_ACCESS_TEAM_DOMAIN` + `CF_ACCESS_AUD` (+ `CF_ACCESS_ALLOWED_EMAILS_RAW`). App kiểm chữ ký JWT
  của Access ở mọi request, `/app/login` tự chuyển vào `/app`, và có thể bỏ trống
  `DASHBOARD_API_KEY`. Khi đã bật Access, loopback **không** còn được tin (cloudflared kết nối từ
  loopback). Tunnel trỏ tới `http://127.0.0.1:8000`, không dùng `localhost` (cổng chỉ mở IPv4).
- Sau khi sửa CSS: `python build_bundle.py --target app --no-purge` (tạo `app.bundle.css`), rồi
  tăng `?v=` trong `src/api/static/app/index.html`.

---

## Cấu hình

Tất cả biến môi trường được khai báo trong `.env.example`. Các biến quan trọng:

| Biến | Bắt buộc | Mô tả |
|------|----------|------|
| `DISCORD_TOKEN` | ✅ | Bot token từ Discord Developer Portal |
| `PERPLEXITY_API_KEY` | ✅ | API key cho AI analysis |
| `OWNER_USER_ID` | ✅ | Discord User ID của owner (single-user mode) |
| `CF_ACCESS_TEAM_DOMAIN`, `CF_ACCESS_AUD`, `CF_ACCESS_ALLOWED_EMAILS_RAW` | — | Bật đăng nhập qua Cloudflare Access (kiểm JWT `Cf-Access-Jwt-Assertion`). Xem `.env.example`. |
| `DASHBOARD_API_KEY` | ✅ khi truy cập từ xa mà không dùng Cloudflare Access | Khoá đăng nhập giao diện/API. Trình duyệt đăng nhập ở `/app/login` (cookie HttpOnly); script gửi header `X-API-Key`. Bỏ trống = chỉ truy cập được từ chính máy chủ. |
| `DATABASE_URL` | ✅ | PostgreSQL, vd `postgresql+asyncpg://user:pass@host/db` |
| `ENVIRONMENT` | — | `development` (mặc định) · `test` · `production` (tắt `/docs` và `/openapi.json`) |
| `MORNING_CHANNEL_ID` | — | Channel nhận Morning Brief lúc 08:30 ICT |
| `EOD_CHANNEL_ID` | — | Channel nhận EOD Brief lúc 15:00 ICT |
| `DISCORD_ALERT_CHANNEL_ID` | — | Channel nhận cảnh báo (scan watchlist, proactive watch, thesis bị vô hiệu, rủi ro vị thế, đèn kế hoạch). Bỏ trống = tắt các cảnh báo này, không dồn sang kênh brief. |
| `DISCORD_DECISION_CHANNEL_ID` | — | Channel nhận post-mortem / replay quyết định; trống thì dùng `MORNING_CHANNEL_ID` |
| `SCHEDULER_USER_ID` | — | User ID chạy scheduled briefs (thường = OWNER_USER_ID) |
| `CORS_ORIGINS_RAW` | — | Danh sách origin chính xác, phân cách bằng dấu phẩy. API gửi cookie nên **không chấp nhận `*`** (lỗi khi khởi động). Method cho phép: GET/POST/PUT/PATCH/DELETE; header: `Content-Type`, `X-API-Key`, `X-Request-ID`. |
| `QUOTE_SHARED_MAX_AGE_SECS` | — | **Mặc định `0` = tắt.** > 0: trong giờ giao dịch, QuoteService dùng lại giá mà process khác (API/bot) đã lưu vào `market_quote_cache` trong N giây thay vì gọi CTCK lần nữa. Khuyến nghị `20` cho cả hai process khi bật (ADR `docs/architecture/adr-0001-shared-quote-store.md`). |
| `AI_DAILY_BUDGET_CALLS`, `AI_DAILY_BUDGET_TOKENS` | — | Ngân sách AI theo ngày ICT, mỗi process; `0` = không giới hạn |
| `AI_CIRCUIT_FAILURES`, `AI_CIRCUIT_COOLDOWN_S` | — | Circuit breaker của `AIClient` (mặc định 5 lỗi liên tiếp → nghỉ 60 giây) |
| `MOCK_MARKET` | — | `true` để bỏ qua market API thật trong dev |
| `DISCORD_GUILD_ID` | — | Guild ID để sync slash commands nhanh hơn (khuyến nghị) |

`DISCORD_TOKEN`, `PERPLEXITY_API_KEY` và `DASHBOARD_API_KEY` được đọc thành `SecretStr` và bị che
trong log.

---

## Slash Commands

| Command | Mô tả |
|---------|------|
| `/watchlist add·remove·list·scan` | Quản lý danh sách theo dõi |
| `/thesis add·list·close·aggregate`, `/review_thesis`, `/conviction` | Kế hoạch nắm giữ / thesis |
| `/pretrade <ticker>` | Phân tích trước khi mua/bán |
| `/buy`, `/sell`, `/correct_trade`, `/dividend` | Ghi giao dịch |
| `/portfolio`, `/history`, `/link_thesis`, `/position_lock`, `/position_unlock` | Danh mục, lịch sử, gắn thesis, khoá cổ phiếu |
| `/quote`, `/quote_bulk` | Giá |
| `/morning_brief`, `/eod_brief` | Gọi brief thủ công |
| `/log_decision`, `/replay`, `/lessons`, `/memory` | Nhật ký quyết định, trí nhớ |
| `/run_replay_scheduler`, `/run_snapshot` | Chạy tay job replay / snapshot thesis (qua job runner) |
| `/health`, `/help` | Trạng thái hệ thống, trợ giúp |

Mọi lệnh, nút và reaction chỉ nhận từ `OWNER_USER_ID`.

---

## Development

### Chạy tests

```bash
pytest
# hoặc với coverage
pytest --cov=src --cov-report=term-missing
pytest tests/characterization                    # khoá kết quả tính toán (golden)
node --test src/api/static/app/tests/*.test.js   # JS của /app
ruff format --check src tests && ruff check src tests
PYTHONPATH=. lint-imports --no-cache             # 11 contract ranh giới
```

Test chạy trên SQLite in-memory. Riêng characterization và
`tests/readmodel/test_savepoint_sources.py` còn chạy trên PostgreSQL 16 ở CI (job
"Characterization (Postgres 16)", `TEST_ON_POSTGRES=1`); phần còn lại của bộ test chưa chạy được
trên Postgres.

### Thêm slash command mới

1. Tạo file `src/bot/commands/<tên>.py` với class `<Tên>Cog`; cog chỉ gọi service/readmodel
2. Đăng ký trong `src/bot/app.py` → `_register_cogs()`
3. Bot tự sync tree lên Discord sau khi khởi động lại (cây lệnh là `OwnerOnlyTree`)

### Thêm AI agent mới

1. Tạo `src/ai/prompts/<tên>.py` — định nghĩa `SYSTEM_PROMPT`, `SPEC: PromptSpec`, `build_*_prompt()`
2. Tạo `src/ai/agents/<tên>.py` — sử dụng `AIClient` và `SPEC`
3. Segment sở hữu gọi agent; chỉ `src/ai/agents/*` được import `src/ai/client.py`
   (contract `domain-no-ai-client`)

### Migrations

```bash
# Tạo migration mới
alembic revision --autogenerate -m "mô tả thay đổi"

# Apply
alembic upgrade head

# Rollback 1 bước
alembic downgrade -1
```

Chuỗi migration hiện tại (một head, tuyến tính):

| Revision | Nội dung |
|---|---|
| `0001_baseline` | Baseline gộp, sinh từ model |
| `0002_drop_daily_agendas` | Bỏ bảng `daily_agendas` |
| `0003_deriv_sim` | Giả lập phái sinh |
| `0004_job_runs` | Sổ `job_runs` của job runner |
| `0005_positions_open_unique` | Một vị thế mở cho mỗi (user, mã) — D-01 |
| `0006_composite_indexes`, `0007_behavior_log_index` | Index ghép — D-26 |
| `0008_decision_lesson_status` | Trạng thái bài học replay — S-13 |
| `0009_decision_source_ref` | Tín hiệu thực thi idempotent theo `source_ref` — A-23 |
| `0010_thesis_snapshot_date` | Một snapshot mỗi thesis mỗi ngày — S-14 |
| `0011_decision_thesis_set_null` | Xoá thesis giữ nhật ký quyết định — D-07 |
| `0012_profile_snapshot_date` | `snapshot_date` hồ sơ nhà đầu tư kiểu Date (ngày ICT) — D-09 |
| `0013_fk_indexes_alert_dedup` | Index FK, unique dedup cảnh báo đang mở — D-06, D-33 |
| `0014_outbox` | Bảng `outbox` cho side effect ra ngoài |

Quy ước: revision id ≤ 32 ký tự; index trên bảng đang chạy dùng `CREATE INDEX CONCURRENTLY`
(trong `autocommit_block`); trước unique index thì kiểm tra trùng và **dừng** kèm danh sách dòng
trùng (không tự xoá dữ liệu); mọi migration có `downgrade`. CI chạy upgrade, downgrade bản mới
nhất, kiểm tra một head và `alembic check`.

DB tạo trước khi gộp baseline không nâng cấp tại chỗ được — chạy `scripts/reset_db.sh` (xoá schema
`public`, dựng lại từ đầu; chặn khi `ENVIRONMENT=production`).

---

## Triển khai production

```bash
# Build image
docker compose build --no-cache

# Khởi động
docker compose up -d

# Kiểm tra logs
docker compose logs -f api
docker compose logs -f bot

# Restart một service
docker compose restart bot
```

**Lưu ý production:**
- Dùng PostgreSQL thay SQLite: `DATABASE_URL=postgresql+asyncpg://...`
- Set `ENVIRONMENT=production` trong `.env`
- Đặt `OWNER_USER_ID` (bot từ chối mọi người khi trống) và `DASHBOARD_API_KEY` (hoặc cấu hình
  Cloudflare Access: `CF_ACCESS_*`) nếu truy cập
  `/app` từ máy khác (qua reverse proxy/tunnel; cổng 8000 chỉ mở trên loopback)
- `CORS_ORIGINS_RAW` chỉ liệt kê origin thật, không dùng `*`
- Chạy migration trước khi khởi động api/bot (`docker compose up migrate`, hoặc
  `alembic upgrade head`)
- Worker outbox chạy trong process bot (mỗi 20 giây): cảnh báo ghi từ API chỉ được gửi khi bot chạy
- Cache readmodel và event bus nằm trong bộ nhớ từng process, nên API chạy **một** worker
  (`scripts/entrypoint.sh`: `--workers 1`). Tăng số worker thì phải chuyển cache sang chỗ dùng chung
  trước, nếu không xoá cache sau khi ghi chỉ có tác dụng ở worker xử lý request đó
- `QUOTE_SHARED_MAX_AGE_SECS` mặc định tắt; bật (vd `20`) trên cả API và bot nếu log còn
  `http_guard.host_blocked`
- Đặt `DISCORD_GUILD_ID` để slash commands sync ngay — không đặt thì mất ~1 giờ để propagate toàn cầu

---

## License

Private repository. All rights reserved.
