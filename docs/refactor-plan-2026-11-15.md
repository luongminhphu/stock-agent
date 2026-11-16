# Kế hoạch tái cấu trúc stock-agent — Giai đoạn 1: Khám phá & đề xuất

Ngày: 15/11/2026 · Nhánh: `claude/exciting-edison-cdrq86`

Giai đoạn này **chưa sửa code ứng dụng**. Mọi thay đổi trong nhánh đều là tài liệu, bản mẫu HTML
tĩnh và font tự host.

## 0. Tóm tắt và những gì cần anh/chị duyệt

### 0.1 Cần quyết định trước khi sang Giai đoạn 2

| # | Quyết định | Đề xuất của tôi |
|---|---|---|
| Q1 | Chọn hướng thiết kế A / B / C (§4) | **C · Bằng chứng trước** làm nền. Mượn của A cách viết câu “tiền lệ nói gì” và cột ghi chú bên lề. Mượn của B phím tắt `j`/`k`/`⌘K` và kiểu chia đôi bảng–chi tiết trên màn rộng. |
| Q2 | Duyệt kiến trúc thông tin mới: 5 điểm đến *Hôm nay · Danh mục · Kế hoạch · Thị trường · Phái sinh*; Paper chuyển vào Phái sinh › Giả lập; Accuracy/Backtesting chuyển vào Kế hoạch › Kiểm chứng (§3.4) | Duyệt |
| Q3 | Sửa ngay 4 lỗi nghiêm trọng **trước** khi tái cấu trúc, mỗi lỗi một PR nhỏ (§2.1). Không lỗi nào làm đổi kết quả tính toán. | Duyệt |
| Q4 | **[Đổi kết quả]** Chuyển cột tiền/giá/khối lượng sang `Numeric`/Decimal (D-02, D-03). Việc này làm `avg_cost` và `realized_pnl` lệch ở chữ số thập phân cuối. | Tách sang **giai đoạn sau** khi đã có characterization test. Trong lúc tái cấu trúc giữ nguyên `Float`. |
| Q5 | **[Đổi kết quả hiển thị]** Thống nhất một quy tắc “giá hiện tại” cho mọi panel (D-19). Hiện có 3 quy tắc, nên lãi/lỗ sau giờ giao dịch lệch nhau giữa các panel. | Duyệt nguyên tắc; chốt quy tắc cụ thể trong PR riêng, có ảnh trước/sau. |
| Q6 | **[Đổi nội dung]** Brief tạo qua API sẽ có đủ ngữ cảnh như brief tạo từ bot: PnL, thesis, bài học (A-22). | Duyệt |
| Q7 | Thêm xác thực cho API dashboard bằng **một API key tĩnh** trong header (SEC-01/02/03), không làm OAuth. Mặc định bind `127.0.0.1`. | Duyệt — đúng tinh thần `boring-by-default` cho chế độ một người dùng. |
| Q8 | Dependency | **Không thêm dependency nào.** Đề xuất **bỏ** Chart.js và plugin annotation đang tải từ CDN (hai phiên bản lệch nhau, không có SRI), thay bằng lõi SVG tự viết `charts/core.js`, đã phác trong `_shared/proto.js`. Không dùng Web Components hay build tool JS. Font tự host từ `@fontsource` (OFL) là file tĩnh. Đồng thời bỏ Google Fonts. |

### 0.2 Năm phát hiện quan trọng nhất

1. **Review thesis chạy qua event bị mất dữ liệu nhưng vẫn báo Discord** (S-01, Critical, tôi đã tự
   kiểm chứng). Session của `ThesisReviewListener` (`src/thesis/thesis_review_listener.py:161`)
   không bao giờ `commit()`. Review AI, trạng thái thesis và thay đổi watchlist đều bị rollback,
   trong khi embed “Thesis invalidated” và `ThesisClosedEvent` (kích hoạt AI post-mortem) vẫn được
   phát. Lỗi này chỉ xảy ra với review kích hoạt từ `decision_service.py:716`; review gọi qua API hay
   lệnh bot vẫn commit bình thường nhờ `get_db` / `db_session`.
2. **API dashboard không có xác thực và bind `0.0.0.0`** (SEC-01/02). Ai truy cập được cổng là
   mua/bán, xoá thesis và gọi AI tốn tiền được. Lệnh Discord cũng không giới hạn cho owner
   (SEC-11/12).
3. **Event bus mất sự kiện và phát trước khi commit** (S-03/S-04/A-02). Bus nằm trong bộ nhớ, giao
   nhiều nhất một lần. `UserActionEvent` (SELL) được phát trước khi giao dịch commit, nên thesis có
   thể bị đóng dù lệnh bán đã rollback. API và bot chạy hai bus riêng nên cache dashboard không
   được làm mới (S-16).
4. **Scheduler bỏ việc khi khởi động lại và có job chết hẳn** (S-06/S-07/S-15). Không có sổ ghi lần
   chạy hay cơ chế chạy bù, nên bot khởi động lại lúc 08:46 là mất brief sáng hôm đó. Một ngoại lệ
   nằm ngoài `try` làm `tasks.loop` dừng vĩnh viễn. Brief vẫn chạy (và tốn AI) vào ngày Tết.
5. **Trên giao diện, hành động buổi sáng bị giấu và độ tin cậy chưa được thể hiện** (§1.2):
   - Brief nằm trong tab “Bối cảnh” và đang thu gọn.
   - Nhãn lẫn Anh–Việt (*Unrealized P&L, Win rate, Edge, Confidence, Signal*).
   - Số đợt bằng chứng chỉ là chữ nhỏ.
   - Lỗi kỹ thuật thô hiện thẳng lên giao diện (`502 Derivatives data unavailable: 403 Forbidden`).
   - Trên điện thoại, bảng phải cuộn ngang.

### 0.3 Nguồn và giới hạn

- **`ui-ux-pro-max`:** gói skill trong môi trường này **chỉ có `SKILL.md`**. Không có
  `scripts/search.py` và không có `references/`.
  - Vì vậy tôi **không chạy** được `--design-system`, `--domain` hay `--persist`.
  - Mọi chỗ ghi “ui-ux-pro-max” trong tài liệu này đều lấy từ **bảng 10 nhóm quy tắc trong
    SKILL.md**, không phải kết quả tra cứu. Tôi không bịa kết quả tìm kiếm.
  - Các tham số density/motion/variance ở §4 là lựa chọn của tôi theo bảng “Design Dials” trong
    SKILL.md.
  - Sang Giai đoạn 2, nếu có `search.py` thì chạy lại với truy vấn
    `"fintech stock portfolio decision dashboard data-dense"` để đối chiếu. Nếu không, MASTER.md
    sẽ được viết tay.
- **`modern-web-guidance`:** đã tra và áp dụng 4 guide: `dark-mode-toggle`, `responsive-table`,
  `dialog`, `visually-stable-font-fallbacks` (§4.5).
- **`dataviz`:** dùng phương pháp chọn dạng biểu đồ, quy tắc màu và lớp hover. Bảng màu giá VN được
  kiểm tương phản bằng script WCAG (§4.4). Bảng màu phân loại cho RRG sẽ chạy
  `validate_palette.js` ở Giai đoạn 3, vì bản mẫu chưa có biểu đồ nhiều series.
- **Rà backend:** 4 agent chạy song song, chỉ đọc code (adapter/ranh giới; scheduler/event;
  schema/truy vấn; bảo mật), và tôi rà frontend. Báo cáo đầy đủ ở `docs/audit/2026-11-15/`.
  Tôi tự kiểm chứng lại các phát hiện Critical.
- **Ảnh giao diện hiện tại** (`docs/design/redesign/_before/`) chụp trên DB SQLite có dữ liệu mẫu.
  Môi trường không gọi được API CTCK (403), nên các ô tiền lệ hiện “Không lấy được dữ liệu”. Ảnh
  vẫn đủ để rà bố cục, nhãn và trạng thái lỗi.

---

## 1. Rà giao diện hiện tại

Nguồn: ảnh chụp 5 tab (`docs/design/redesign/_before/`, 1440 px và 390 px), báo cáo
`docs/audit/2026-11-15/frontend.md` (F-01…F-40) và `security.md` (SEC-06). Thang điểm là 1–5 cho
mỗi nhóm trong **bảng 10 nhóm quy tắc của `ui-ux-pro-max` (SKILL.md)**: 5 = đạt đủ “Key checks”,
1 = mắc phần lớn “Anti-patterns”.

### 1.1 Chấm điểm từng tab

| # | Nhóm quy tắc (ưu tiên) | Bảng | Phái sinh | Paper | Kế hoạch & QĐ | Bối cảnh | Bằng chứng chính |
|---|---|---|---|---|---|---|---|
| 1 | Accessibility (CRITICAL) | 2 | 3 | 3 | 2 | 2 | Màu tăng `#21A33B` chỉ đạt **3.3:1** trên nền trắng của theme sáng mặc định (tôi đã kiểm lại). Ô heatmap và dòng thesis chỉ dùng được bằng chuột. Toast không có `aria-live`. Modal tự viết không bẫy focus và không trả focus. |
| 2 | Touch & Interaction (CRITICAL) | 2 | 3 | 3 | 3 | 3 | Nút B/S trong bảng 30×28 px; `--btn-h-sm` 28 px; `.modal-close` 32 px |
| 3 | Performance (HIGH) | 2 | 3 | 3 | 2 | 2 | Tải sẵn dữ liệu của tab đang ẩn. ~18 + N request. Mỗi dòng thesis gọi riêng một conviction timeline. Hai bản Chart.js (4.4.0 và 4.4.3) tải từ CDN, không có SRI. Các module bị nạp hai lần do `?v=` lệch nhau (F-03). |
| 4 | Style Selection (HIGH) | 3 | 3 | 3 | 3 | 3 | Ngôn ngữ thiết kế HSC khá đồng nhất, nhưng có 8 cách đặt tên màu giá, 173 mã hex nằm ngoài token và 149 `style=` trong template JS |
| 5 | Layout & Responsive (HIGH) | 2 | 3 | 3 | 3 | 3 | Bảng cuộn ngang ở 390 px. Nền sidebar bị cắt khi trang dài. 12 breakpoint khác nhau, không cái nào là token. |
| 6 | Typography & Color (MEDIUM) | 2 | 2 | 2 | 2 | 2 | ~182 khai báo cỡ chữ < 12 px. Nhãn lẫn Anh–Việt: *Unrealized P&L, Win rate, Edge, Confidence, Signal, Profit factor, Status: active/closed*. Ô trần/sàn ở watchlist dùng màu cam/xanh lá thay vì tím/cyan. |
| 7 | Animation (MEDIUM) | 2 | 3 | 3 | 3 | 3 | `flash-up/down` khi giá đổi. 10 animation chạy vô hạn, không có quy tắc reduced-motion toàn cục. Canvas RRG fade bỏ qua reduced-motion. |
| 8 | Forms & Feedback (MEDIUM) | 3 | 3 | 3 | 2 | 2 | Lỗi hiện thô (`502 Derivatives data unavailable: 403 Forbidden`). `.catch(()=>null)` khiến lỗi trông như dữ liệu rỗng. 9 bộ class cho trạng thái loading/empty/error. Chỉ 5/11 khu vực có nút “Thử lại”. “Áp dụng gợi ý AI” không làm gì vì thiếu `#aiApplyModal` (F-02, đã kiểm lại). |
| 9 | Navigation Patterns (HIGH) | 3 | 3 | 3 | 2 | 2 | Có hash router nhưng không deep-link được tới mã, thesis hay drawer. Brief nằm trong “Bối cảnh”, thu gọn sẵn. Tab Kế hoạch dồn 4 phần (kế hoạch, thesis chi tiết, nhật ký, vòng phản hồi). |
| 10 | Charts & Data (LOW) | 3 | 3 | 4 | 2 | 2 | Biểu đồ conviction **hai trục y** (anti-pattern trong `dataviz`). RRG vẽ bằng canvas, không có bảng thay thế. Màu chart hard-code (`#22c55e` đạt 2.28:1). Paper dùng SVG có crosshair (tốt). |
| | **Tổng / 50** | **24** | **29** | **30** | **24** | **24** | |

Điểm cao nhất thuộc về **Paper** và **Phái sinh**, hai tab ít dùng nhất. Ba tab của luồng làm việc
hằng ngày (Bảng, Kế hoạch, Bối cảnh) đều chỉ đạt 24/50.

### 1.2 Năm điểm nghẽn trải nghiệm lớn nhất

1. **Luồng buổi sáng bị cắt thành 3 tab.**
   - Brief nằm ở *Bối cảnh* (thu gọn), “Việc cần làm hôm nay” ở *Bảng*, kế hoạch ở *Kế hoạch &
     Quyết định*.
   - Không có màn nào trả lời câu hỏi “sáng nay tôi cần xem gì”.
   - Dấu “Cập nhật HH:MM” trỏ tới các id không tồn tại trong DOM (`#kpiUpdatedAt`,
     `#portfolioUpdatedAt`), nên người dùng không biết dữ liệu cũ hay mới.
   - → Màn **Hôm nay** chia theo pha sáng / trong phiên / cuối phiên (§3.4).
2. **Độ không chắc chắn bị nén thành một con số tiếng Anh.**
   - Cột “WIN 3T / WIN 6T / EDGE / CONFIDENCE / SIGNAL” biến thống kê tiền lệ thành “tín hiệu”.
   - Số đợt bằng chứng chỉ là chữ nhỏ; không có khoảng kết quả (p10–p90) hay mức nền của mã ngay
     cạnh xác suất.
   - Cách trình bày này đi ngược triết lý “không dự báo”.
   - → Đưa số đợt và độ tin lên trước. Hiện khoảng kết quả và mức nền. Đổi nhãn sang tiếng Việt
     (“Xác suất lãi”, “Gợi ý thống kê”, “Bằng chứng”).
3. **Lỗi trông giống “không có gì”, hoặc lộ chi tiết kỹ thuật.**
   - Có 9 bộ class trạng thái khác nhau.
   - Nhiều panel nuốt lỗi; panel khác in thẳng `err.message`, vừa khó hiểu vừa là đường XSS
     (SEC-06).
   - Nút “Áp dụng gợi ý AI” không làm gì.
   - → Component `state-view` dùng chung (đang tải / rỗng / lỗi kèm “Thử lại”); thông điệp lỗi
     bằng tiếng Việt dựa trên `error.code` ở v2.
4. **Điện thoại không dùng được trong phiên.**
   - Bảng cuộn ngang; nút mua/bán 30×28 px; khoảng 182 khai báo chữ dưới 12 px.
   - 5 tab trên cùng bị chen chúc.
   - → Bottom nav 5 mục; bảng chuyển thành dòng xếp dọc ở ≤ 760 px; vùng chạm ≥ 44 px; chữ nhỏ
     nhất 12 px.
5. **Màu giá không đạt AA và có yếu tố kích thích.**
   - Màu tăng `#21A33B` đạt 3.3:1 trong theme mặc định.
   - Có 8 cách đặt tên màu giá; trần/sàn ở watchlist sai quy ước.
   - Có `flash-up/down` khi giá nhảy.
   - Theme mặc định là sáng và bỏ qua `prefers-color-scheme`.
   - → Token màu giá mới đạt AA ở cả hai theme (§4.4), luôn kèm ký hiệu; không nhấp nháy; mặc định
     theo hệ thống.

### 1.3 Phát hiện frontend cần sửa sớm (độc lập với redesign)

| Mã | file:dòng | Mức | Phát hiện | Đề xuất | Công |
|---|---|---|---|---|---|
| F-01 | `purgecss_safelist.json` | High | PurgeCSS xoá ≥ 18 class sinh động (`acc-verdict-tag--*`, `avc-verdict--*`, `avc-fill--*`, `dq-tag--*`, `qt-pt-prio--*`), nên badge lên production không có style | Thêm pattern vào safelist | S |
| F-02 | `js/modules/thesis/thesis-service.js:347`, `js/app.js:336` | High | Thiếu `#aiApplyModal`. URL apply không khớp route `api/routes/thesis.py:779`. | Khôi phục modal và sửa URL, hoặc ẩn nút | S |
| F-03 | `accuracy-loader.js:11-12`, `dashboard-loader.js:33-34` | High | `api/client.js`, `utils/dom.js`, `utils/format.js` bị import cả có và không có `?v=1`, nên nạp hai lần và việc gộp request trùng bị chia đôi | Thống nhất specifier | S |
| F-04 | `css/base/hsc-tokens.css:18-22,86-90` | High | Tương phản màu giá dưới AA (bảng §4.6 trong frontend.md) | Sửa token tạm thời trước khi có redesign | S |
| SEC-06 | 20+ chỗ | High | `innerHTML` không qua `esc()` | Xem §2.1 | M |

Kiến trúc JS hiện tại (§2 trong frontend.md):

- 13 import chéo giữa các module anh em; `baserate-drawer.js` bị dùng như thư viện định dạng.
- 4 biến `window.*` làm cầu nối.
- `js/quick-trade.js` là IIFE chết.
- Code trùng lặp: 7 hàm escape, 3 `fmtPct`/`fmtVnd`, 18 `fetch()` đi vòng qua client.
- `rrg-chart.js` dài 1 404 dòng gánh 7 trách nhiệm.
- `dashboard-loader.js` render vào 3 tab.

Cấu trúc đích ở §3.7.

---

## 2. Rà backend

Báo cáo chi tiết, có `file:dòng` cho từng phát hiện, nằm ở:

- `docs/audit/2026-11-15/adapters.md` (A-01…A-37)
- `docs/audit/2026-11-15/scheduler-events.md` (S-01…S-26, bảng 15 job, bảng event)
- `docs/audit/2026-11-15/schema-query.md` (D-01…D-33)
- `docs/audit/2026-11-15/security.md` (SEC-01…SEC-17)

Bảng dưới gộp các phát hiện **Critical/High** và các phát hiện Medium quyết định kiến trúc đích.
Công sức: S ≤ ½ ngày, M ≤ 2 ngày, L > 2 ngày.

### 2.1 Bảng phát hiện

| Mã | Segment | file:dòng | Mức | Skill | Phát hiện | Đề xuất | Rủi ro khi sửa | Công |
|---|---|---|---|---|---|---|---|---|
| S-01 | thesis | `thesis/thesis_review_listener.py:161,291` | **Critical** | idempotency-and-side-effects | Review chạy qua event không commit, nhưng vẫn phát `ThesisInvalidated`/`ThesisClosed` | `await session.commit()` sau `review_thesis`. Chỉ phát event **sau** commit. Thêm test tích hợp. | Thấp; đây là sửa lỗi | S |
| SEC-01/02/03 | api | `api/deps.py:58-91`, `api/__main__.py:10` | **Critical\*** | auth-and-authorization | Không xác thực, bind `0.0.0.0`, tin `{user_id}` lấy từ URL | Dependency API key cho mọi `/api/v1` (so sánh bằng `hmac.compare_digest`). Bind `127.0.0.1`. Bỏ URL nhiều người dùng. | Thấp; frontend gửi header | S |
| SEC-06 | frontend | 20+ chỗ (xem security.md) | High | security-discipline | Dữ liệu API và `err.message` đưa vào `innerHTML` mà không qua `esc()` | Bọc `esc()` ngay. Ở Giai đoạn 3 component chỉ nhận `textContent`/`esc`. Thêm CSP. | Thấp | M |
| SEC-11/12, A-13 | bot | `bot/commands/*`, `bot/signal_reaction_listener.py:136` | High | auth-and-authorization | Mọi thành viên guild chạy được mọi lệnh và tạo được tín hiệu mua/bán bằng reaction. `latest_active_by_ticker` không lọc theo `user_id`. | Thêm `interaction_check` toàn cục theo `OWNER_USER_ID`; reaction chỉ nhận từ owner; repository nhận `user_id` | Thấp | S |
| A-02, S-04 | portfolio/core | `portfolio/trade_usecase.py:341-360` | High | idempotency-and-side-effects | `UserActionEvent` được phát qua `create_task` **trước** commit, nên SELL có thể đóng thesis dù giao dịch rollback | Phát sau commit qua hook `after_commit`, giữ tham chiếu tới task | TB; luồng giao dịch | M |
| S-03 | platform | `platform/event_bus.py:67,126-137,169-215` | High | idempotency / error-handling | Bus in-memory giao nhiều nhất một lần; dedup ghi trước khi giao; dead-letter không ai đọc; dùng logging stdlib | Giữ bus in-memory (boring). Ghi dedup **sau** khi giao thành công. Dead-letter có giới hạn kèm log cấu trúc và metric. Với side effect quan trọng (Discord, AI) chuyển sang bảng `outbox` trong Postgres (§3.2). | TB | M |
| S-06/07/15 | bot | `bot/scheduler.py` (15 job) | High | idempotency / observability | Không có sổ ghi lần chạy, không chạy bù, loop chết vĩnh viễn, chạy cả ngày lễ | Runner chung: lịch giao dịch, bảng `job_runs` (UNIQUE `job, run_date`), chạy bù, không bao giờ raise, log thời lượng (§3.3) | TB | L |
| S-02/08/22 | platform | `platform/scheduler_monitor.py`, `platform/health.py` | High | observability-by-default | Cảnh báo lỗi job không bao giờ tới Discord. Job phát event báo “xanh” dù brief lỗi. `/health` luôn 200. | Gắn kênh cảnh báo. Job chỉ báo thành công khi việc thật xong. `/ready` kiểm tra DB (có timeout), worker của bus, `job_runs` gần nhất, trạng thái block của CTCK. | Thấp | M |
| S-05 | bot | `bot/app.py` | High | error-handling-as-design | `on_close` không phải event của discord.py, nên `shutdown()` không chạy | Override `Bot.close()`: xả bus, huỷ loop, `aclose()` AIClient | Thấp | S |
| A-01, A-25 | api | `api/routes/readmodel.py:71-95`; `api/routes/briefing.py:111-140` | High | idempotency-and-side-effects | GET có side effect: quét watchlist làm bắn cảnh báo; GET brief tạo AI brief tốn tiền | GET chỉ đọc, trả về `stale: true`. Quét và tạo brief dùng `POST`, có khoá. | Thấp | S |
| D-01 | portfolio | `portfolio/models.py`, `portfolio/repository.py` | High | data-modeling-discipline | Không có ràng buộc “một vị thế mở cho mỗi (user, ticker)”, mua/bán không khoá dòng | Partial unique index `WHERE qty > 0 AND closed_at IS NULL` + `SELECT … FOR UPDATE`. Migration kiểm tra trùng trước. | TB; cần dọn dữ liệu trùng nếu có | M |
| D-24 | market | `market/candle_store.py` `_replace` | High | migration-safety / error-handling | DELETE nến đã commit rồi mới upsert theo từng chunk, nên lỗi giữa chừng làm mất lịch sử vĩnh viễn và baserate tính trên dữ liệu thiếu | Gói delete + upsert + cập nhật coverage trong **một** transaction | Thấp | S |
| D-14/15/16/19 | readmodel/thesis | `readmodel/thesis_query_service.py`; `thesis/repository.py` | High | query-discipline / hunt-n-plus-one | Danh sách thesis tải toàn bộ review kèm text cho 500 thesis; subquery không lọc user; today-loop dựng cả projection chỉ để lấy ticker | Chỉ tải review mới nhất (window function), lọc theo user, tách query lấy ticker riêng. **Có characterization test trước** vì có tie-break khi hai review trùng `reviewed_at`. | TB [CALC] | M |
| D-21 | readmodel | nhiều `*_query_service.py` | Medium→High trên PG | error-handling-as-design | Nuốt ngoại lệ rồi dùng tiếp cùng session. Trên Postgres, một câu lỗi làm hỏng mọi panel phía sau. Test SQLite không phát hiện được. | `async with session.begin_nested()` cho từng panel tuỳ chọn, hoặc tách session riêng | Thấp | S |
| D-29 | api/UI | `js/modules/dashboard/dashboard-loader.js` | Medium | performance-and-scaling | Một lần tải gọi ~18 + N HTTP; server truy vấn lặp (vị thế mở ×5, review mới nhất ×5) | Endpoint tổng hợp theo màn hình trong readmodel (§3.5) | TB | M |
| A-03…A-12 | api/bot | `api/routes/{portfolio,readmodel,rrg,derivatives,plans,memory}.py`, `bot/commands/portfolio.py:299-390` | High | backend-design:audit | Logic nghiệp vụ nằm trong adapter: `/link_thesis`, refresh snapshot chỉ có ở api, dòng thời gian giao dịch, RRG, hedge (`next()` không có default nên trả 500), quy tắc stop < entry, payload AI | Đưa về service của segment sở hữu (§3.1, bảng di chuyển) | Thấp–TB | M×8 |
| A-30/33/35/31 | thesis/ai/watchlist/portfolio | xem adapters.md | High/Med | backend-design:audit | Ba vòng phụ thuộc ai↔thesis, thesis↔portfolio, thesis↔watchlist; thesis gọi `AIClient.chat` trực tiếp | Port/protocol được inject từ bootstrap; event `ThesisReviewed`; `ai.agents.PostMortemAgent` | Cao với portfolio↔thesis (luồng giao dịch) | L |
| S-19 | ai | `ai/client.py` | Medium | performance / idempotency | Không có circuit breaker, ngân sách chi phí, hay tôn trọng `Retry-After`; `PromptCache` không dùng; usage chỉ log ở DEBUG | Tầng AI chung (§3.6) | Thấp | M |
| S-21 | market | `market/adapters/*` | Medium | performance-and-scaling | Rate limit tính theo từng process, nên API và bot cộng lại gọi CTCK gấp đôi | Chỉ một process (bot/worker) gọi CTCK định kỳ; API đọc DB/cache. Nếu vẫn cần, token bucket lưu trong Postgres. | TB | M |
| SEC-07, A-18/19 | api/bot | nhiều route và cog | Medium | error-handling-as-design | `str(exc)` lộ ra người dùng | Handler toàn cục: lỗi domain → 4xx có `code`; lỗi khác → 500 chung kèm `trace_id` | Thấp | M |
| D-11/13 | migrations/tests | `migrations/`, `tests/conftest.py` | Medium | migration-safety / testing-with-discernment | Baseline đã gộp nên DB cũ không lên được nếu không `stamp`; test chạy SQLite `create_all` | Viết quy trình `alembic stamp`; thêm job pytest chạy với Postgres cho characterization test và readmodel | Thấp | S |

\* Critical nếu cổng API truy cập được từ ngoài máy chủ.

Medium/Low còn lại (D-04…D-10, D-17, D-18, D-20, D-22, D-25…D-33, S-09…S-14, S-16…S-18, S-20,
S-23…S-26, A-14…A-17, A-20…A-29, A-32, A-34, A-36, A-37, SEC-04/05/08/09/10/13–17) được gom vào
các PR backend ở §5.

### 2.2 Vi phạm ranh giới module

Kết quả `lint-imports` hiện tại: **4/4 contract KEPT**. Lý do là các contract chỉ cấm `*.models`.
Agent đã thử 4 contract chặt hơn (lưu tạm, chưa commit) và **cả 4 đều gãy**.

| Quy tắc README | Vi phạm (ví dụ) |
|---|---|
| api/bot không import repository | `api/routes/memory.py:48,85`, `api/routes/derivatives.py:146`, `api/routes/readmodel.py:34`, `api/routes/rrg.py:33`, `bot/commands/portfolio.py:323,348`, `bot/commands/memory.py:54`, `bot/commands/thesis_crud.py:25`, `bot/commands/conviction_timeline.py:77` |
| Lỗ hổng của linter | `src/thesis/__init__.py:28` và `src/watchlist/__init__.py:28` re-export repository, nên `from src.thesis import ThesisRepository` lọt qua mọi contract kiểu “cấm `*.repository`” |
| ai không chứa rule thesis/watchlist | `ai/agents/rrg_rotation.py:130-163` (rule BUY/REDUCE/AVOID); `ai/context_builder.py` và `ai/memory/investor_profile.py` truy vấn thẳng ORM thesis/portfolio |
| thesis không gọi AI client | `thesis/post_mortem_service.py:24-25,95-114` |
| portfolio không import thesis/watchlist | 7 import: `portfolio/service.py:200`, `portfolio/pnl_service.py:346`, `portfolio/position_sizing_service.py:352,353,458`, `portfolio/trade_usecase.py:398,542` |
| readmodel chỉ đọc, không gọi market | Không có lệnh ghi (đạt), nhưng có gọi market qua `platform.bootstrap`: `readmodel/enrichment.py:26,40-80`, `readmodel/today_loop_digest.py:25,60-66`, `readmodel/position_board.py:136-163` |
| bot chỉ đăng ký lịch | `bot/scheduler.py` (1 676 dòng) chứa logic của 6 segment |
| Mỗi patch ≤ 1 segment + 1 adapter | `pr-check.yml` đã ép ≤ 2 segment |

### 2.3 Sơ đồ phụ thuộc hiện tại

Số trên cạnh là số câu `import` giữa hai segment (tính cả import nằm trong hàm). Nét đỏ là chiều
gây vòng phụ thuộc.

```mermaid
graph LR
  classDef adapter fill:#fde2e2,stroke:#c0392b
  classDef domain fill:#e2effd,stroke:#2c6fbb
  classDef infra fill:#eee,stroke:#777
  api:::adapter -->|20| market
  api -->|17| readmodel
  api -->|14| thesis
  api -->|13| ai
  api -->|12| portfolio
  bot:::adapter -->|80| platform
  bot -->|23| thesis
  bot -->|11| watchlist
  bot -->|10| portfolio
  readmodel:::domain -->|25| thesis
  readmodel -->|5| watchlist
  readmodel -->|4| portfolio
  readmodel -->|2| market
  thesis:::domain -->|8| ai
  ai:::domain -->|7| thesis
  thesis -->|3| portfolio
  portfolio:::domain -->|5| thesis
  thesis -->|2| watchlist
  watchlist:::domain -->|5| thesis
  portfolio -->|5| market
  briefing:::domain -->|4| ai
  core:::domain -->|3| thesis
  market:::domain -->|25| platform
  platform:::infra -. bootstrap .-> ai & market & thesis & readmodel & portfolio & bot
  linkStyle 13,14,15,16,17,18 stroke:#c0392b,stroke-width:2px
```

Ma trận đầy đủ nằm ở `docs/audit/2026-11-15/adapters.md` §4. Sơ đồ event hiện tại (hai process,
hai bus, event không có ai nghe) nằm ở `scheduler-events.md` §2.

---

## 3. Kiến trúc đích

### 3.1 Segment và hướng phụ thuộc

```mermaid
graph TD
  subgraph Adapters
    api[api · FastAPI routes + DTO v2]
    bot[bot · cogs + Notifier + bảng đăng ký lịch]
  end
  subgraph Read
    readmodel[readmodel · screen queries, chỉ đọc]
  end
  subgraph Domain
    briefing
    thesis
    watchlist
    portfolio
    core[core · định tuyến UserAction]
  end
  subgraph Upstream
    market[market · quote, OHLCV, baserate, RRG]
    ai[ai · client chung, agents, prompts, schemas]
  end
  platform[platform · config, db, log, bus, outbox, scheduling runner, health]
  api --> readmodel & briefing & thesis & watchlist & portfolio & market
  bot --> readmodel & briefing & thesis & watchlist & portfolio & core
  readmodel --> thesis & watchlist & portfolio & market
  briefing --> ai & market
  thesis --> ai & market
  watchlist --> market
  portfolio --> market
  core --> thesis & watchlist & portfolio
  Domain --> platform
  Upstream --> platform
```

**Quy tắc mới**, mỗi quy tắc là một contract trong `.importlinter`:

1. `adapters-no-repository`: `src.api` và `src.bot` không import `src.*.repository`. Repository bị
   bỏ khỏi `__all__` của package.
2. `adapters-no-orm` (giữ như hiện tại).
3. `ai-no-domain-rules`: `src.ai` không import `src.thesis`, `src.watchlist`, `src.portfolio`. Ngữ
   cảnh đi vào ai dưới dạng DTO, qua tham số.
4. `domain-no-ai-client`: chỉ `src.ai.agents` được import `src.ai.client`.
5. `portfolio-independent`: `src.portfolio` không import thesis/watchlist/briefing (theo README).
   Cần tra cứu thesis thì dùng port được inject.
6. `readmodel-read-only`: `src.readmodel` không import `src.ai.agents`, `src.market.adapters` hay
   service ghi của domain. Giá thị trường đi qua một port `PriceReader` (tôi đề xuất ghi ADR thay vì
   cấm tuyệt đối).
7. `layers`: `api | bot` → `readmodel` → `briefing | thesis | watchlist | portfolio | core` →
   `market | ai` → `platform` (contract kiểu `layers` của import-linter, tách vòng trước).
8. Giữ `platform-independent`, `domain-no-adapters`, `market-upstream`.

**Lộ trình bật:** thêm contract mới ở chế độ **warn** (bước CI riêng, `continue-on-error`) trong
một wave; mỗi PR backend giảm vi phạm. Khi về 0 thì gộp vào job `boundaries`. Job `boundaries` hiện
đã chặn merge với 4 contract cũ.

**Bảng di chuyển logic từ adapter về segment**, mỗi dòng là một PR backend nhỏ:

| Từ | Về | API mới của segment |
|---|---|---|
| `bot/commands/portfolio.py:299-390` (`/link_thesis`) | portfolio | `PortfolioService.link_thesis(user_id, ticker, thesis_id)` + lỗi có kiểu |
| `api/routes/portfolio.py:197-235` (refresh snapshot) | portfolio | hook sau commit trong `TradeUseCase` |
| `api/routes/portfolio.py:410-418,545-589` | readmodel | `PortfolioHistoryQuery.timeline(user_id, ticker, limit)` |
| `api/routes/readmodel.py:349-380` | readmodel | `PortfolioTradesQuery.get(user_id)` |
| `api/routes/rrg.py` | market + readmodel | `market.RRGService.thesis_view()`; rule tín hiệu chuyển khỏi `ai/agents/rrg_rotation.py` |
| `api/routes/derivatives.py:136-187,219-253` | portfolio | `HedgeService.plan()`, `DerivativePositionService.book_view()` |
| `api/routes/plans.py:110-277` | thesis + ai | `plan_service.suggest_for_ticker()`, `PlanCheckService.evaluate_one()`, `ai.PlanExplainer(dto)`; quy tắc stop < entry đặt trong `create_plan` |
| `api/routes/thesis.py:141-153,249-262` | thesis | `SuggestService`, `ThesisService.get_with_health()` |
| `api/routes/memory.py`, `bot/commands/memory.py` | ai.memory | `MemoryService.get_snapshot_view()` |
| `bot/commands/thesis_crud.py:238-282` | readmodel | `DashboardService.get_thesis_portfolio_aggregate(enrich=True)` |
| `bot/commands/briefing.py:131-160` + `api/deps.py:228-242` | platform.bootstrap | `build_briefing_service(session)` dùng chung |
| `bot/signal_reaction_listener.py` | core/thesis | tham chiếu có cấu trúc trong embed (ticker, alert_id); `record_execution_signal` dedup theo `source_ref` |

**Tách file trên 600 dòng** (đề xuất cụ thể ở adapters.md §5):

- `bot/scheduler.py` → job theo segment (§3.3).
- `market/baserate.py` → `baserate/{features.py, matching.py, outcomes.py, suggest.py, report.py}`.
- `thesis/decision_service.py` → `decision_log.py`, `decision_outcome.py`, `decision_replay.py`.
- `thesis/review_service.py` → `review_run.py`, `review_apply.py`, `review_queries.py`.
- `readmodel/thesis_query_service.py`, `dashboard_service.py` → theo màn hình (§3.5).
- `api/routes/thesis.py` → `thesis_crud.py`, `thesis_review.py`, `thesis_items.py`.
- `bot/discord_helper.py`, `bot/commands/portfolio.py`, `market/quote_service.py`,
  `market/registry.py`, `watchlist/scan_service.py`, `ai/context_builder.py`,
  `briefing/service.py`, `portfolio/service.py`, `api/routes/portfolio.py` → theo trách nhiệm.

**Mọi việc tách thuần (di chuyển code) đều đi kèm characterization test chạy trước.**

### 3.2 Event bus và side effect

Theo `boring-by-default`: **không** thêm Redis hay message broker. Chỉ một người dùng, tải rất
thấp, Postgres đã có sẵn.

- **Bus in-memory** giữ nguyên cho việc nội bộ không quan trọng, như làm mới cache. Sửa thêm:
  - Ghi dedup sau khi giao thành công.
  - Dead-letter có giới hạn.
  - Log có cấu trúc qua structlog.
  - Mỗi handler có timeout.
  - Tách worker cho handler gọi AI để tránh nghẽn đầu hàng (head-of-line blocking).
- **Bảng `outbox` trong Postgres** cho side effect ra ngoài: gửi Discord, gọi AI tốn tiền, post-mortem.
  - Ghi trong **cùng transaction** với thay đổi nghiệp vụ.
  - Một worker trong process bot đọc bảng bằng `SELECT … FOR UPDATE SKIP LOCKED`, gửi đi, đánh dấu
    `sent_at`. Khoá idempotency là `(kind, dedup_key)` UNIQUE.
  - Cách này cũng giải quyết việc API và bot dùng hai bus khác nhau: API ghi outbox, bot gửi.
- **Thứ tự:** chỉ đảm bảo theo từng `aggregate_id` (thesis hoặc ticker). Một subscriber lỗi không
  làm hỏng subscriber khác (giữ `try/except` cho từng handler) và lỗi được ghi vào outbox để thử lại
  có backoff.
- **Đầu ra:** `docs/architecture/events.md` ở Giai đoạn 2. Bảng ai phát / ai nghe / sau commit hay
  trước commit / side effect lấy từ `scheduler-events.md` §2, kèm sơ đồ đích.

### 3.3 Scheduler theo segment

```
src/platform/scheduling.py      # ScheduledJob(name, at|every, calendar, run, catchup, lock)
                                # runner: VNTradingCalendar gate, job_runs ledger, advisory lock,
                                # structlog contextvars (job, run_id), duration, never raises,
                                # SchedulerMonitor.record_*, alert channel
src/market/jobs.py              # eod_close_capture (14:50, 15:05)
src/thesis/jobs.py              # maintenance, outcome_fill, thesis_snapshot, decision_replay, plan_check
src/watchlist/jobs.py           # reminders, scan (15'), proactive_watch
src/briefing/jobs.py            # morning (08:30), eod (15:00) — gọi use-case trực tiếp, bỏ chặng qua event
src/portfolio/jobs.py           # eod_snapshot, deriv_sim; xoá portfolio_snapshot.morning (event không ai nghe)
src/ai/memory/jobs.py           # investor_profile, memory_consolidate
src/bot/scheduler.py            # chỉ còn: JOBS = [...]; register(bot, JOBS); Notifier để gửi Discord
```

**Bảng `job_runs`:**

```sql
job_runs(id, job, run_date DATE, status, started_at, finished_at,
         error, attempts, UNIQUE(job, run_date))
```

- Khi khởi động, runner chạy bù job trong ngày chưa có `status='ok'` nếu còn trong cửa sổ cho phép.
  Ví dụ: brief sáng được chạy bù tới 10:00; quá giờ thì gửi ghi chú “brief bị lỡ”.
- Job gửi Discord đi qua outbox, nên chạy lại không gửi trùng.
- Migration thêm `job_runs` có thể đảo ngược (`downgrade` = `DROP TABLE`).

### 3.4 Sơ đồ màn hình và luồng (frontend)

```mermaid
flowchart LR
  subgraph Sáng
    H1[Hôm nay · Sáng<br/>brief → cảnh báo → kế hoạch tuần]
  end
  subgraph "Trong phiên"
    B[Danh mục<br/>bảng đang nắm + theo dõi] --> T[Chi tiết mã<br/>#/ma/FPT]
    T --> Q[Quyết định<br/>dialog Mua/Bán · Ghi quyết định]
    T --> P[Kế hoạch mã<br/>#/ke-hoach/FPT]
  end
  subgraph "Cuối phiên"
    H3[Hôm nay · Cuối phiên<br/>đèn kế hoạch → nhật ký → bài học]
  end
  H1 -->|mở mã từ cảnh báo| T
  H1 --> B
  B --> H3
  H3 -->|bài học| L[Kế hoạch › Nhật ký & Kiểm chứng]
  M[Thị trường<br/>heatmap · RRG · catalyst] --> T
  D[Phái sinh<br/>sổ VN30F · hedge · basis · Giả lập]
```

| Điểm đến (route) | Gộp từ tab cũ | Nội dung |
|---|---|---|
| `#/hom-nay` (mặc định) | Bối cảnh (brief), Luận điểm (today loop, đèn) | Sáng / Trong phiên / Cuối phiên. Tự chọn pha theo giờ ICT, người dùng đổi được. |
| `#/danh-muc` | Bảng | Bảng đang nắm + theo dõi. Desktop ≥ 1180 px chia đôi bảng–chi tiết. |
| `#/ma/:ticker` | drawer baserate, chi tiết thesis, biểu đồ giá | Tiền lệ, kế hoạch, giá, nhật ký của mã |
| `#/ke-hoach` (+ `/nhat-ky`, `/kiem-chung`) | Luận điểm, Quyết định, Accuracy, Backtesting | Kế hoạch nắm giữ, nhật ký quyết định, bài học, độ chính xác |
| `#/thi-truong` | Bối cảnh (heatmap, RRG, catalyst) | Bối cảnh thị trường |
| `#/phai-sinh` (+ `/gia-lap`) | Phái sinh, Paper | Sổ VN30F, hedge, basis, giả lập |

**Toàn cục:**

- Tìm kiếm `/` hoặc `⌘K`; mở `#/ma/X`.
- Quote strip có **giờ số liệu**, không đếm ngược.
- Giao diện có 3 trạng thái: Hệ thống / Sáng / Tối.
- Điện thoại dùng bottom nav 5 mục.

### 3.5 API cho giao diện mới

**Quy ước v2** (route mới đặt dưới `/api/v2`; `/api/v1` giữ nguyên tới khi frontend cũ bị xoá):

- **Phong bì:** `{ "data": …, "meta": { "as_of": "2026-11-14", "generated_at": "…", "stale": false, "partial": ["rrg"] } }`.
  - `partial` liệt kê panel bị lỗi, để màn hình vẫn hiển thị phần còn lại.
- **Lỗi:** `{ "error": { "code": "THESIS_NOT_FOUND", "message": "<tiếng Việt cho người dùng>", "trace_id": "…" } }`.
  - Không bao giờ chứa `str(exc)`.
  - Có bảng `code → HTTP` trong `api/errors.py`.
- **Phân trang:** dùng cursor (`?cursor=&limit=`, tối đa 100) cho nhật ký, giao dịch, review. Không
  dùng offset.
- **Kiểu số:** số tiền và giá trả về dạng **số**, giữ nguyên giá trị như hiện tại. Không đổi sang
  chuỗi Decimal cho tới khi Q4 được duyệt. Tỉ lệ dùng dạng `0.64`; frontend lo định dạng.
- **DTO:** đặt trong `api/dto/v2/*.py`, `model_config = ConfigDict(extra="forbid")`.
- **Xác thực:** header `X-API-Key` (Q7).

**Endpoint màn hình**, mỗi endpoint do một query service trong readmodel đảm nhiệm. Bên trong dùng
`asyncio.gather` với **mỗi panel một session** (không dùng chung một AsyncSession), và mỗi panel có
`begin_nested` để chịu lỗi riêng.

| Endpoint | Readmodel | Thay cho (v1) |
|---|---|---|
| `GET /api/v2/screens/today?phase=morning\|session\|eod` | `TodayScreenQuery` | `/briefing/latest`, `/today-loop`, `/readmodel/dashboard/attention`, `/plans`, catalyst… (~8 lệnh gọi) |
| `GET /api/v2/screens/board` | `BoardScreenQuery` (gộp `board` + summary + đèn kế hoạch + cờ sụt sâu) | `/board`, `/plans`, `/readmodel/dashboard/*` |
| `GET /api/v2/screens/ticker/{ticker}` | `TickerScreenQuery` (quote + baserate + plan + 120 nến + nhật ký 10 dòng) | drawer baserate + thesis detail + price chart + decisions |
| `GET /api/v2/screens/plans` | `PlansScreenQuery` | `/plans`, `/decisions`, lessons |
| `GET /api/v2/screens/market` | `MarketScreenQuery` (heatmap, catalyst; RRG lazy) | nhiều route |
| `GET /api/v2/market/rrg?weeks=26` | tách riêng vì tính nặng; cache | `/rrg` |
| `GET /api/v2/screens/derivatives`, `/screens/derivatives/sim` | `DerivativesScreenQuery` | `/derivatives/*`, `/deriv-sim/*` |
| `GET /api/v2/journal?cursor=` | `JournalQuery` | `/decisions`, `/portfolio/trades` |
| `POST /api/v2/scan`, `POST /api/v2/briefs/{phase}` | watchlist / briefing (có khoá, idempotent theo ngày) | GET có side effect (A-01, A-25) |

Lệnh ghi (mua/bán, kế hoạch, quyết định) giữ đường dẫn hiện tại. Chỉ thêm DTO v2 và mã lỗi, nên
lệnh Discord không bị ảnh hưởng.

### 3.6 Tầng AI chung

`ai/client.py` trở thành **điểm duy nhất** gọi Perplexity:

- **Đầu vào/đầu ra:** `AIClient.run(spec: PromptSpec, payload: BaseModel) -> T` với `response_model`
  là Pydantic, có validate và một lần sửa schema khi lỗi.
- **Timeout:** riêng cho từng spec. Brief dài, explain ngắn.
- **Retry:** tối đa 2 lần, chỉ khi gặp 429/5xx; tôn trọng `Retry-After`; **không** retry POST sau
  timeout của request đã gửi đi.
- **Circuit breaker:** đơn giản, đặt trong process.
- **Cache:** `PromptCache` theo `(spec, hash(payload))` kèm TTL cho từng spec. Explain và giải thích
  kế hoạch được cache trong ngày.
- **Ngân sách:** `AI_DAILY_BUDGET_TOKENS` / `AI_DAILY_BUDGET_CALLS`. Vượt ngân sách thì trả lỗi có
  kiểu `AIBudgetExceeded`, giao diện hiện “AI tạm dừng hôm nay”.
- **Log:** `ai.call` dạng có cấu trúc, ở mức INFO: spec, model, tokens, latency_ms, cache_hit,
  trace_id. Không log prompt đầy đủ ở môi trường production.
- **Agent:** chỉ ở `ai/agents/*` và nhận DTO. Thesis, briefing và watchlist không import
  `ai.client`; contract `domain-no-ai-client` kiểm tra điều này.

### 3.7 Cấu trúc thư mục frontend

```
src/api/static/dashboard/
├── index.html                 # shell: <header>, <nav>, <main id="screen">, <dialog>s dùng chung
├── css/
│   ├── tokens.css             # @layer tokens — màu (light-dark), font, spacing, radius, motion
│   ├── base.css               # @layer base — reset, typography, focus, reduced-motion
│   ├── components/*.css       # @layer components — 1 file/component
│   └── screens/*.css          # @layer screens — 1 file/màn hình
├── fonts/                     # woff2 tự host (latin + vietnamese)
├── js/
│   ├── main.js                # bootstrap: router.start()
│   ├── core/
│   │   ├── router.js          # hash router, deep link #/ma/FPT, giữ scroll, focus <h1> khi đổi màn
│   │   ├── store.js           # createScreenStore(): {status: idle|loading|ready|empty|error, data, error}
│   │   ├── api.js             # fetch có X-API-Key, AbortController, gộp request trùng (in-flight map), mã lỗi v2
│   │   ├── format.js          # số VN, %, ngày ICT, dấu ±; tách từ utils/format.js
│   │   ├── escape.js          # esc(), html`` tagged template tự escape mọi ${}
│   │   └── keys.js            # phím tắt toàn cục (/, ⌘K, g h, g d, j/k)
│   ├── components/
│   │   ├── num-table.js       # bảng số: sticky header, xếp hàng dọc ≤ 760px, sort, j/k
│   │   ├── kpi.js  pill.js  light.js  evidence.js (tally/conf)  range-bar.js
│   │   ├── drawer.js  modal.js (<dialog> native)  toast.js  form-field.js
│   │   └── state-view.js      # loading/empty/error thống nhất
│   ├── charts/
│   │   ├── core.js            # scale, axis, grid, crosshair+tooltip, đọc màu từ CSS vars, ResizeObserver
│   │   ├── price.js  episodes.js  spark.js  heatmap.js  rrg.js  timeline.js  distribution.js
│   └── screens/
│       ├── today/   board/   ticker/   plans/   market/   derivatives/
│       │   └── index.js (mount/unmount, 1 store, 1 lệnh gọi /screens/*) + view-*.js
└── dashboard.bundle.css       # build_bundle.py (concat theo @layer + PurgeCSS)
```

**Tách các file lớn:**

- `rrg-chart.js` (60 KB) → `charts/rrg.js` (vẽ) + `screens/market/view-rrg.js` (dữ liệu, chú
  giải, AI giải thích).
- Hai file `quick-trade.js` → một `screens/ticker/trade-dialog.js` + `components/form-field.js`.
- `adjust-position.js` → `screens/ticker/adjust-dialog.js`.
- `dashboard-loader.js` → bỏ hẳn, thay bằng `screens/*/index.js`.

**Quy tắc:**

- Mỗi màn hình có **một store**, **một** lệnh gọi `/screens/*` (cộng lazy khi cần), và `api.js`
  gộp các request trùng.
- `innerHTML` chỉ được nhận chuỗi tạo bởi `html`` ` (tự escape). Thêm script CI grep `innerHTML\s*=`
  ngoài `core/escape.js`.
- Class sinh động thêm vào `purgecss_safelist.json`. Tăng `?v=` mỗi lần build.
- Xoá `inline-migrated.css`, `hsc-tokens.css`, `variables.css` cũ khi màn hình cuối được chuyển.

---

## 4. Ba hướng thiết kế

Bản mẫu nằm ở `docs/design/redesign/`. Mở `index.html` để xem bảng màu kèm tỉ lệ tương phản và
liên kết tới cả 9 màn.

```bash
python3 -m http.server -d docs/design/redesign 8766
```

Font không tải được qua `file://` vì CORS, nên cần mở qua HTTP như trên.

Dữ liệu trong bản mẫu là **dữ liệu giả**. Cả 3 hướng dùng chung kiến trúc thông tin ở §3.4 và
chung lõi vẽ `_shared/proto.js` (biểu đồ giá có crosshair và tooltip, dải tiền lệ, sparkline), là
bản phác của `charts/core.js`.

### 4.1 Ý tưởng

| | A · Sổ cái tĩnh | B · Bàn điều khiển | C · Bằng chứng trước |
|---|---|---|---|
| Ý tưởng | Báo cáo biên tập. Câu chữ trước, số bên lề. Đường kẻ mảnh thay cho thẻ. | Bảng điều khiển ưu tiên nền tối, rail icon, chia đôi bảng–chi tiết, phím tắt. | Mỗi đợt tiền lệ là một ô (biểu đồ đơn vị): “9/14 đợt có lãi” thay cho “64%”. |
| Hợp với | Đọc brief buổi sáng, ra quyết định chậm | Theo dõi trong phiên trên màn rộng | Hiểu độ không chắc chắn ngay khi nhìn, kể cả trên điện thoại |
| Rủi ro | Kém dày đặc khi danh mục > 20 mã | Dễ “kích thích” hơn; chữ mono nhỏ | Thẻ chiếm chỗ hơn bảng; danh mục > 26 đợt cần gộp ô |
| Variance / Density / Motion | 3 / 7 / 2 | 5 / 9 / 3 | 7 / 7 / 3 |
| Mặc định | Theo hệ thống | **Tối** (vẫn chọn Hệ thống / Sáng được) | Theo hệ thống |

### 4.2 Font (tự host, subset latin + tiếng Việt, OFL)

| | Tiêu đề | Giao diện | Số |
|---|---|---|---|
| A | Source Serif 4 (variable) | Inter (variable) | Inter `tabular-nums` |
| B | IBM Plex Sans 600 | IBM Plex Sans 400/500 | IBM Plex Mono |
| C | Be Vietnam Pro 600/700 | Be Vietnam Pro 400/500 | JetBrains Mono (variable) |

Mỗi hướng có `@font-face` fallback chỉnh `size-adjust`/`ascent-override` để chữ không nhảy khi
font tải xong. Chỉ preload một file (subset tiếng Việt của font giao diện), `font-display: swap`.
Tổng dung lượng font trong `_shared/fonts` là 532 KB **cho cả 3 hướng**. Hướng được chọn chỉ cần
khoảng 120–180 KB.

### 4.3 Token chung (tên giống nhau ở cả 3 hướng)

```
--bg --surface --surface-2 --rule --rule-strong --text --text-muted --accent --accent-soft --focus
--up --down --ref --ceil --floor        (màu giá VN, luôn đi kèm ▲▼■ hoặc chữ “trần/sàn”)
--ok/--warn/--bad hoặc chip--ok/warn    (đèn kế hoạch: hình tròn/thoi/vuông + chữ)
--chart-ink --chart-grid
--s1…--s7  --radius  --fs-xs…--fs-2xl  --font-ui --font-num (--font-display)
```

Màu được khai báo bằng `light-dark()`. `:root { color-scheme: light dark }` đổi theo
`<meta name="color-scheme">` thông qua `:has()`, theo guide `dark-mode-toggle`.

### 4.4 Bảng màu và tương phản (WCAG, tính bằng script)

Định dạng: tỉ lệ trên nền / trên thẻ. Mọi màu chữ đạt **≥ 4.5:1 (AA)**.

| Hướng · chế độ | Nền / thẻ | Tăng | Giảm | Tham chiếu | Trần | Sàn | Chữ phụ |
|---|---|---|---|---|---|---|---|
| A sáng | `#FBF9F4`/`#FFFFFF` | `#0B7A3B` 5.2/5.4 | `#C2262E` 5.5/5.8 | `#8A6400` 5.1/5.4 | `#7A3BB0` 6.5/6.8 | `#086F80` 5.6/5.8 | 6.5/6.9 |
| A tối | `#191815`/`#22211D` | `#52C784` 8.3/7.6 | `#FF7A72` 7.0/6.4 | `#E2B54A` 9.3/8.4 | `#C9A0FF` 8.4/7.6 | `#4CCFDD` 9.5/8.7 | 7.1/6.4 |
| B sáng | `#F4F6F9`/`#FFFFFF` | `#04783F` 5.2/5.6 | `#C3242A` 5.4/5.8 | `#876200` 5.1/5.6 | `#8A35C6` 5.7/6.2 | `#00727F` 5.2/5.7 | 6.4/6.9 |
| B tối | `#0B0E13`/`#121821` | `#3BD68A` 10.3/9.5 | `#FF6464` 6.7/6.2 | `#F0C64A` 11.9/10.9 | `#D292FF` 8.6/7.9 | `#3DD3EE` 10.8/10.0 | 7.3/6.7 |
| C sáng | `#F6F5F2`/`#FFFFFF` | `#0A7B4A` 4.9/5.3 | `#BE2B32` 5.4/5.9 | `#8B6200` 5.0/5.5 | `#7C3CB8` 6.0/6.6 | `#04707E` 5.3/5.8 | 6.2/6.8 |
| C tối | `#111318`/`#191C23` | `#4AD394` 9.8/9.0 | `#FF7070` 6.9/6.3 | `#EBC152` 10.9/10.0 | `#CD9CFF` 8.7/8.0 | `#4BD0E3` 10.1/9.3 | 7.4/6.8 |

Màu không bao giờ đứng một mình:

- Tăng / giảm / tham chiếu: `▲ ▼ ■` (A, B) hoặc `↑ ↓ =` (C), luôn kèm dấu `+`/`−`.
- Trần / sàn: mũi tên kèm chữ “trần” / “sàn”.
- Đèn kế hoạch: tròn = đúng, thoi = xem lại, vuông = sai, viền đứt = chưa có, luôn kèm chữ.
- Tiền lệ: ô đặc = lãi, ô rỗng hoặc hình thoi = lỗ.

### 4.5 Phong cách biểu đồ (theo `dataviz`)

**Giá:**

- Một đường 2 px, vùng tô 7%, lưới ngang mờ, nhãn trục bên phải làm tròn tới 500 đ.
- Các mức kế hoạch là đường nét đứt có nhãn trực tiếp (mức sai = `--down`, mục tiêu = `--up`, giá
  vốn = chữ phụ).
- Crosshair và tooltip “N phiên trước · giá”. Không vẽ nến trong bản đầu.

**Phân phối tiền lệ:**

- Mỗi đợt một dấu trên trục %. Có vạch 0 và vạch trung vị.
- Dấu lãi và dấu lỗ khác cả hình lẫn màu.
- Chú thích ghi khoảng 10–90%.

**Độ tin cậy:**

- A: chữ “14 đợt · độ tin vừa”.
- B: thước 4 vạch kèm số.
- C: biểu đồ đơn vị với tần suất tự nhiên.

**Heatmap, RRG, timeline (Giai đoạn 3):**

- Heatmap dùng thang **phân kỳ** `--down` → xám trung tính → `--up`, ô có nhãn %.
- RRG theo dõi tối đa 8 series, màu phân loại cố định theo ngành, **chạy `validate_palette.js`**
  cho cả sáng và tối. Mỗi quadrant có chú thích chữ.
- Biểu đồ luôn có chế độ xem bảng thay thế.

**Chuyển động:**

- Không nhấp nháy khi giá đổi (bỏ `flash-up`/`flash-down`).
- Không đếm ngược, không confetti, không huy hiệu.
- Chuyển trạng thái tối đa 120–160 ms; mọi chuyển động tắt khi `prefers-reduced-motion`.

**Guide `modern-web-guidance` đã áp dụng:**

- `dark-mode-toggle`: gốc CSS giữ `color-scheme: light dark`; meta được áp bằng script inline ngay
  sau `<meta>` để không nhá sai màu; có trạng thái “Hệ thống”.
- `responsive-table`: wrapper có `role="region"` + `tabindex="0"` + `aria-labelledby`; xếp hàng
  dọc ở 390 px.
- `dialog`: kế hoạch Giai đoạn 3 dùng `<dialog>` native với `showModal()` và `closedby`. **Không**
  tự viết focus trap / `aria-modal` / khoá cuộn.
- `visually-stable-font-fallbacks`: `size-adjust` trên `@font-face` fallback.

### 4.6 Checklist trước khi giao bản mẫu (10 nhóm `ui-ux-pro-max` theo SKILL.md)

| Nhóm | Kết quả trên bản mẫu | Còn lại cho Giai đoạn 3 |
|---|---|---|
| Accessibility | Màu chữ ≥ 4.5:1 cả sáng lẫn tối. Thẻ thật cho nút và liên kết. `:focus-visible` toàn cục. Biểu đồ có `role="img"` và `aria-label`. Wrapper bảng có `role=region` và `tabindex`. | Thêm bảng thay thế cho biểu đồ. Kiểm thử với trình đọc màn hình. |
| Touch | Nút ≥ 40 px trên desktop, ≥ 44 px cho tìm kiếm và bottom nav trên điện thoại. Bottom nav cao 56 px. | Nút chip lọc ở C đang cao 36 px, cần nâng lên 44 px. |
| Performance | Chỉ preload một font. Fallback dùng `size-adjust`. Không phụ thuộc CDN. Biểu đồ SVG nhẹ. | Đo LCP/INP trên shell thật. |
| Style | Mỗi hướng một ngôn ngữ nhất quán. Icon SVG, không dùng emoji. | — |
| Layout | Không có cuộn ngang ở 1440 px và 390 px (đã đo `scrollWidth`). Bảng xếp dọc ở ≤ 760 px. | Kiểm tra ở 1024 px. |
| Typography & Color | Chữ nhỏ nhất 12 px. Số dùng tabular. Toàn bộ nhãn tiếng Việt. Màu giá luôn kèm ký hiệu. | — |
| Animation | Không có animation nền; chỉ phản hồi trạng thái; có `prefers-reduced-motion`. | — |
| Forms & Feedback | Chưa có (bản mẫu không có form). | Dialog mua/bán dùng `<dialog>` native, lỗi hiển thị cạnh trường nhập. |
| Navigation | 5 điểm đến; bottom nav ≤ 5; có liên kết “← Danh mục”. | Router với deep link `#/ma/FPT`. |
| Charts | Có chú giải; lãi/lỗ khác cả hình lẫn màu; crosshair và tooltip trên biểu đồ giá; không dùng hai trục y. | Chạy `validate_palette.js` cho RRG. |

### 4.7 Ảnh bản mẫu

- A: [board](design/redesign/a-so-cai/board.html) · [ticker](design/redesign/a-so-cai/ticker.html) · [brief](design/redesign/a-so-cai/brief.html)
- B: [board](design/redesign/b-ban-dieu-khien/board.html) · [ticker](design/redesign/b-ban-dieu-khien/ticker.html) · [brief](design/redesign/b-ban-dieu-khien/brief.html)
- C: [board](design/redesign/c-bang-chung/board.html) · [ticker](design/redesign/c-bang-chung/ticker.html) · [brief](design/redesign/c-bang-chung/brief.html)

Ảnh chụp desktop 1440 px và điện thoại 390 px của từng màn nằm ở `docs/design/redesign/_shots/`.

---

## 5. Lộ trình sau khi duyệt

### Giai đoạn 0.5 — sửa lỗi nghiêm trọng (PR riêng, không đổi kết quả tính toán)

1. **S-01:** commit trong `ThesisReviewListener` và chỉ phát event sau commit. Kèm test tích hợp.
2. **SEC-01/02/03/05:** API key cho dashboard, bind `127.0.0.1`, bỏ URL `{user_id}`. Frontend gửi
   header.
3. **SEC-11/12/13, A-13:** chặn lệnh và reaction Discord không phải từ owner.
4. **SEC-06:** bọc `esc()` ở 20+ chỗ trong frontend hiện tại, và thêm CSP.

### Giai đoạn 2 — nền móng

1. **Characterization test** (chạy trên SQLite **và** Postgres):
   - baserate: `analyze` cho chuỗi nến cố định → snapshot các trường `win_prob_60/120`,
     `median_120`, `p10/p90`, `typical_drawdown`, `episodes`, `confidence`, `suggestion`, xác suất
     chạm Stop/Target.
   - Chỉ báo: MA, RSI, biên 52 tuần, động lượng 3 tháng.
   - Portfolio: VWAP có phí, bán một phần/toàn bộ, cổ tức, `edit_position`, giá trị `repr(float)`
     chính xác.
   - Phái sinh: ký quỹ, lãi/lỗ, basis, hedge theo beta.
   - Deriv-sim: vùng đệm 5 điểm %.
   - Readmodel: `/board`, thesis list kèm scoring và tie-break, today-loop, portfolio aggregate,
     backtesting/accuracy.
   - Plan: đèn xanh/vàng/đỏ cho bộ ca cố định.
2. **`.importlinter`:** thêm 5 contract mới ở chế độ warn; bỏ repository khỏi `__all__`.
3. **Tầng AI chung (§3.6)** và handler lỗi toàn cục, DTO v2 (§3.5).
4. **Scheduler:** runner chung, `job_runs`, outbox (migration đảo ngược được), tách job theo
   segment. Mỗi segment một PR.
5. **Frontend:**
   - `design-system/stock-agent/MASTER.md`, viết tay nếu không có `search.py`.
   - `tokens.css`, `core/`, `components/`, `charts/core.js`.
   - Shell mới chạy song song: `/dashboard?v2=1` hoặc `/app`.
6. **`CLAUDE.md`:**
   - Stack; lệnh chạy, build CSS, test, `lint-imports`.
   - Ranh giới module, quy ước màu giá, MASTER.md là nguồn sự thật cho design.
   - Quy tắc escape, safelist, thứ tự ưu tiên skill.

### Giai đoạn 3 — mỗi PR một màn hình kèm phần backend nó cần

Thứ tự:

1. Khung app (điều hướng, router, tìm kiếm, quote strip).
2. Danh mục (`/screens/board`).
3. Chi tiết mã + Kế hoạch + dialog quyết định.
4. Hôm nay (brief / today loop / quyết định).
5. Thị trường (heatmap, RRG, catalyst).
6. Phái sinh.
7. Giả lập, Kiểm chứng.

PR backend thuần (tách file, chuyển logic) không trộn với PR giao diện. Checklist mỗi PR theo đúng
yêu cầu: `ruff`, `lint-imports`, `pytest`, characterization test không đổi, `build_bundle.py`,
dark+light, desktop+390 px, bàn phím, reduced-motion, lệnh Discord liên quan, `/security-review`,
mô tả tiếng Việt kèm ảnh trước/sau.

### Giai đoạn 4 — chuẩn hoá

- Skill dự án `.claude/skills/stock-ui/` và `.claude/skills/stock-backend/`.
- Cập nhật README, README của từng segment, `docs/architecture/`.
- `/claude-security` mức vừa.

---

## Phụ lục — tệp trong nhánh này

```
docs/refactor-plan-2026-11-15.md          (tài liệu này)
docs/audit/2026-11-15/{adapters,scheduler-events,schema-query,security,frontend}.md
docs/design/redesign/index.html            (so sánh 3 hướng)
docs/design/redesign/_shared/{proto.js,fonts/}
docs/design/redesign/{a-so-cai,b-ban-dieu-khien,c-bang-chung}/{style.css,board.html,ticker.html,brief.html}
docs/design/redesign/_before/*.png         (giao diện hiện tại)
docs/design/redesign/_shots/*.png          (bản mẫu desktop + 390 px)
```

---

## Trạng thái (cập nhật sau Giai đoạn 2)

**Đã duyệt:** hướng C; Q1–Q8 theo đề xuất. Q4 (Decimal) hoãn.

| Hạng mục | Trạng thái |
|---|---|
| 0.5 — S-01 (review không commit) | ✅ Đã sửa. Thêm `publish_after_commit` cho `ThesisClosed`. |
| 0.5 — SEC-01/02/03/05 | ✅ `DASHBOARD_API_KEY` + cookie HttpOnly. `{user_id}` phải là owner. Mặc định bind 127.0.0.1. |
| 0.5 — SEC-11/12/13, A-13 | ✅ Chỉ owner được dùng lệnh, nút và reaction. |
| 0.5 — SEC-06/17 | ✅ `esc()` ở 20+ chỗ. CSP + header bảo mật. |
| 2.1 Characterization test | ✅ 38 golden: baserate, chỉ báo, P&L, phái sinh, sim, plan, board, scoring. |
| 2.2 `.importlinter` | ✅ 5 contract chặt ở chế độ cảnh báo; `domain-no-ai-client` đã chuyển sang blocking. |
| 2.3 Tầng AI chung | ✅ Retry-After, không retry khi timeout, circuit breaker, ngân sách ngày, log `ai.call`, cache tuỳ chọn, `PostMortemAgent`. |
| 2.4 Lỗi + DTO v2 | ✅ `hide_exc` thay ở 24 chỗ. `trace_id` theo request. Che bí mật trong log. `api/dto/v2`. |
| 2.5 Scheduler | ✅ Runner chung + `job_runs` + chạy bù cho cả 15 job; job brief đã chuyển về briefing. ⏭ Chuyển job của thesis / watchlist / portfolio / market / ai.memory sang `<segment>/jobs.py`: mỗi segment một PR ở Giai đoạn 3. |
| Event bus | ✅ `docs/architecture/events.md`. ⏭ Outbox, A-02 (UserAction trước commit), sự kiện không ai nghe. |
| 2.6 Nền móng frontend | ✅ MASTER.md, `/app` (token, core, components, charts, trang `#/_thanh-phan`), test JS, job CI frontend. |
| 2.7 `CLAUDE.md` | ✅ |

**Giai đoạn 3 bắt đầu bằng:**

1. Khung app: quote strip thật, tìm kiếm.
2. `GET /api/v2/screens/board` (readmodel) và màn Danh mục.

**Còn mở:**

- Characterization test chạy trên Postgres: conftest hiện chỉ cho phép SQLite. Cần một job CI
  riêng. *(Đã xong ở #102: job "Characterization (Postgres 16)", `TEST_ON_POSTGRES=1`.)*
- PurgeCSS chưa được cài trong môi trường này: bundle của `/app` đang ở dạng `--no-purge`.

## Trạng thái Giai đoạn 3 (cập nhật 16/11/2026)

Mỗi màn một PR (readmodel + api), đọc qua đúng một lệnh `/api/v2/screens/*`:

| Bước | PR | Màn / route |
|---|---|---|
| 1. Khung app | #85 | quote strip (`/api/v2/shell/market-strip`), tìm mã (`/api/v2/symbols`) |
| 2. Danh mục | #86 | `#/danh-muc` — `/screens/board` |
| 3. Chi tiết mã + kế hoạch + quyết định | #87 | `#/ma/:ticker` — `/screens/ticker/{t}` |
| 4. Hôm nay | #88 | `#/hom-nay` — `/screens/today` |
| 5. Thị trường | #89 | `#/thi-truong` — `/screens/market` (RRG lazy) |
| 6. Phái sinh | #90 | `#/phai-sinh` — `/screens/derivatives` |
| 7. Kế hoạch, Kiểm chứng, Giả lập | #91 | `#/ke-hoach{,/nhat-ky,/kiem-chung}` — `/screens/plans`; `#/phai-sinh/gia-lap` |

**Lệnh ghi (đã xong):** mua/bán từ chi tiết mã, có "Hỏi AI trước" (#92); lập, sửa, đóng kế
hoạch (#93); mở/đóng vị thế phái sinh và điều khiển giả lập (#94); thêm mã theo dõi (#95).
`/app` đủ mọi thao tác nên dashboard cũ đã gỡ; `/dashboard` chuyển hướng 308 sang `/app`, đăng
nhập ở `/app/login` (#112). **Còn mở:** route `/api/v2/market/rrg`, trail RRG, chia đôi
bảng–chi tiết ở màn rộng, cảnh báo gần mức sai trong "Việc cần làm".

## Trạng thái Giai đoạn 4 / đợt hoàn tất (16/11/2026)

Đối chiếu với code ở nhánh tích hợp. Số PR lấy từ hậu tố "(#NN)" trong `git log`; các commit
chưa có số PR (chưa merge lên `main`) ghi theo SHA ngắn.

### Đã xong

**Đúng kết quả và side effect**

| Mã | Việc | PR / commit |
|---|---|---|
| A-02 / S-04 | `UserActionEvent` và replay sau SELL chỉ chạy sau commit (`publish_after_commit`, `spawn_after_commit`) | #97 |
| D-24 | Ghi nến + coverage trong một transaction | #98 |
| D-01 | Một vị thế mở cho mỗi mã (partial unique index, migration `0005`) + `FOR UPDATE` khi mua/bán | #99 |
| S-05 | Tắt bot thật sự dừng scheduler, xả event bus, đóng AI client | #100 |
| A-01 / A-25 | GET không còn quét watchlist hay gọi AI; tạo brief là `POST` | #101 |
| D-21, D-27, D-13, Q5 / D-19 | SAVEPOINT cho mỗi nguồn tuỳ chọn của readmodel; sửa khoá xoá cache brief; job CI characterization trên Postgres 16; một quy tắc giá `Quote.settled_price` cho mọi panel | #102 |
| S-03 | Event bus: dedup ghi sau khi giao, dead-letter giới hạn 200, timeout từng handler | `2a87bdb` |
| §3.2 outbox | Bảng `outbox` (migration `0014`), `enqueue_outbox` trong transaction, worker SKIP LOCKED + backoff trong process bot (20 giây); cảnh báo thesis bị vô hiệu đi qua outbox, `ThesisInvalidatedEvent` bỏ | `41879cf`, `e303574`, `abf98fe` |
| S-17 | Xoá job `portfolio_snapshot.morning`, `PortfolioSnapshotListener`, `PortfolioSnapshotRequested/ReadyEvent`; xoá `SignalDetectedEvent` không ai nghe | `3335ea8`, `929e266`, `505fb84` |
| S-13 | Replay nhận việc theo `lesson_status` (migration `0008`), không gọi AI hai lần; trigger tay qua `run_job` | `b75f461` |
| A-23 | Reaction đọc ref có cấu trúc ở footer; tín hiệu thực thi idempotent theo `source_ref` (migration `0009`) | `454e106` |
| S-14 | Snapshot thesis qua job runner, chỉ ngày giao dịch, một dòng mỗi thesis mỗi ngày (migration `0010`) | `96925c8` |
| D-07 | Xoá thesis giữ nhật ký quyết định (`ON DELETE SET NULL`, migration `0011`) | `2ba0816` |
| D-09 | `snapshot_date` hồ sơ nhà đầu tư là ngày ICT kiểu Date (migration `0012`); sửa annotation snapshot portfolio | `ce71f7e` |
| D-06 / D-33 | Index FK `position_edits`/`reminders`, unique dedup cảnh báo đang mở (migration `0013`, kiểm tra trùng thì dừng) | `598cbf7` |
| D-18 | Kiểm chứng gom theo ngày giờ VN; độ chính xác verdict tổng hợp bằng SQL (đổi output đã duyệt) | `42357e4` |
| S-23, S-25 | Bảo trì thesis 08:25 trước brief 08:30; điền outcome chạy sau khi chụp giá đóng cửa 15:05 thành công; docstring scheduler liệt kê mọi JobSpec (có test) | `ca87d92` |

**Ranh giới (4 contract ownership của Giai đoạn 2 nay đều chặn merge — tổng 9 contract)**

| Mã / contract | Việc | PR / commit |
|---|---|---|
| `readmodel-read-only` | readmodel nhận quote/context service được inject, không gọi service locator; api không import repository | #103 |
| A-37 / `adapters-no-repository` | `/memory` qua `MemoryService` (#104, #105); `/link_thesis` qua `PortfolioService.link_thesis` (`020c6a7`); `/thesis aggregate`, `/conviction` qua `ThesisService` (`2e83424`); universe chụp giá qua `readmodel.universe_query` (`92e90c8`); catalyst bảo trì qua readmodel (`9a7b8d8`); contract chuyển sang blocking, bỏ `.importlinter-strict` | `8ae8ba5` |
| `ai-no-domain` | Ngữ cảnh vào ai qua `ai/context_ports.py`, provider ở thesis/portfolio, wire ở `platform.bootstrap` | #106, #107 |
| `portfolio-independent` | portfolio tra thesis/watchlist qua `portfolio/ports.py` (`ThesisLookup`, `SignalLookup`) | #108, #109, #110 |
| Job theo segment (§3.3) | `thesis/jobs.py` (`dcef1ec`), `watchlist/jobs.py` (`6d9273c`), `portfolio/jobs.py` (`56f1ba6`), `market/jobs.py` (`7054000`), `ai/memory/jobs.py` (`d34a7c8`); `briefing/jobs.py` từ Giai đoạn 2. `bot/scheduler.py` chỉ còn JobSpec, giờ và gửi Discord | — |

**Hiệu năng và truy vấn**

| Mã | Việc | PR / commit |
|---|---|---|
| D-20 | Lọc tín hiệu cũ trong SQL trước LIMIT | `b63f3d3` |
| D-22 | Một session mỗi request, không giữ transaction qua lệnh lấy giá | `8424537` |
| D-25 | `get_stats` gộp 8 truy vấn đếm thành 2 | `942c12f` |
| D-26 | Index ghép (migration `0006`, `0007`) | #106, #107 |
| D-28 / A-24 | Xoá cache màn hình sau commit (`invalidate_after_commit`); giao dịch và quyết định cũng xoá cache | `8f29c3d` |
| D-30 | Cache nến và báo cáo baserate là LRU có giới hạn | `5ecc74c` |
| D-31 | Bỏ N+1 ở scan, P&L, snapshot EOD, kích hoạt lại cảnh báo | `d0f5e6c` |
| S-21 | `QuoteService` dùng chung `market_quote_cache` giữa API và bot (ADR 0001). **Mặc định tắt** (`QUOTE_SHARED_MAX_AGE_SECS=0`) | `2460207` |

**Bảo mật**

| Mã | Việc | PR / commit |
|---|---|---|
| SEC-08 / 09 / 10 | DTO v1 kế thừa `V1RequestModel` (`extra="forbid"`), kiểu `Ticker`/`DerivCode`, giới hạn độ dài và giá trị; ticker trong path/query có pattern | `7a52b71` |
| SEC-04 | CORS từ chối origin `*`, liệt kê method/header cụ thể | `672b55d` |
| SEC-14 / S-24 | `SecretStr` cho token Discord và key Perplexity; bot từ chối mặc định khi `OWNER_USER_ID` trống | `ca87d92` |
| SEC-15 | Bọc dữ liệu không tin cậy trong prompt (`<data>`), tắt mention trên Discord | `48eff49` |

**Adapter mỏng — bảng di chuyển §3.1 (A-03…A-12)**

| Từ | Về | Trạng thái |
|---|---|---|
| `/link_thesis` | `PortfolioService.link_thesis` + lỗi có kiểu | ✅ `020c6a7` |
| refresh snapshot ở api | hook `TradeUseCase.after_commit` → `refresh_snapshot_after_commit` | ✅ `089f4ed` |
| dòng thời gian giao dịch | `readmodel.portfolio_history_query.PortfolioHistoryQuery.timeline` | ✅ `d232aba` |
| payload giao dịch danh mục | `readmodel.portfolio_query_service.PortfolioTradesQuery.get` | ✅ `27bae8d` |
| RRG | `market.RRGService` | ⏭ route vẫn gộp mã, tính trail và cache; rule tín hiệu vẫn ở `ai/agents/rrg_rotation.py` (A-34) |
| derivatives: sổ vị thế, hedge | `DerivativePositionService.book_view` (A-26); hedge ở `readmodel.derivatives_screen.hedge_view` (thay cho `HedgeService.plan`) | ✅ `5837871`, #90 |
| plans | `thesis.plan_service` (gợi ý, kiểm tra, `validate_plan_levels`), `thesis.explain_plan` → `ai.PlanExplainer` nhận DTO có kiểu | ✅ `8179168`, `572535b`, `2cccb66` |
| thesis | `SuggestService` (A-15), `ThesisService.get_with_health` (A-16) | ✅ `cfc7cb9` |
| memory | `MemoryService` | ✅ #104, #105 |
| `/thesis aggregate` | readmodel | ⏭ một phần: tickers qua `ThesisService`, nhưng cog vẫn tự lấy giá và vị thế (A-21) |
| briefing | `platform.bootstrap.build_briefing_service` | ⏭ một phần: api dùng factory (`full_context=False`); cog và `BriefingListener` còn tự wire (A-22) |
| reaction listener | ref có cấu trúc, dedup `source_ref` | ✅ A-23 |

**Giai đoạn 4 (tài liệu)**

- Skill dự án `.claude/skills/stock-ui/SKILL.md` và `.claude/skills/stock-backend/SKILL.md`.
- README gốc (chỉ `/app`, `/app/login`, biến môi trường mới, CORS, `OWNER_USER_ID` bắt buộc cho
  bot, migration tới `0014`), README của từng segment, `docs/architecture/README.md`,
  `events.md` đối chiếu lại với code.

### Còn mở

**Chờ chủ dự án**

- **Q4 Decimal:** hoãn; tiền và giá vẫn là `Float`.
- **Q6 / A-22 brief đủ ngữ cảnh qua API:** `build_briefing_service(full_context=True)` đã có;
  api vẫn `full_context=False` cho tới khi duyệt đổi nội dung brief.
- **Luật backend Target > Entry** (`thesis.plan_service.validate_plan_levels`, trả 422 mới): chờ
  xác nhận.

**Side effect và vận hành**

- Các side effect Discord khác vẫn đi qua event bus trong bộ nhớ, chưa qua outbox: proactive
  watch, rủi ro vị thế, embed post-mortem (và AI post-mortem).
- Job dọn dòng outbox đã gửi (vd quá 30 ngày).
- `BriefingRequestedEvent` không còn nơi phát (subscriber thừa) — xoá hoặc dùng lại.
- S-10: worker bus chạy tuần tự các handler; handler gọi AI có thể chặn cảnh báo.
- S-16: cache readmodel theo process; bot ghi không xoá cache của API. `scripts/entrypoint.sh`
  chạy uvicorn `--workers 2` trong khi readmodel giả định một worker.
- S-11: tín hiệu `strong_move` chưa dedup theo ngày; chưa CAS trạng thái cảnh báo.
- S-12: nhắc lịch gửi xong mới commit một lần ở cuối.
- S-18 (phần còn lại): task nền không giữ tham chiếu ở `ai/agents/replay.py`,
  `ai/memory/memory_service.py`, `market/quote_service.py`.
- S-09 (phần còn lại): logger stdlib ở `thesis/thesis_review_listener.py`,
  `market/rrg_service.py`, `ai/agents/rrg_rotation.py`, `bot/discord_helper.py`,
  `bot/commands/thesis_embeds.py`.

**Schema và truy vấn**

- D-04: cột kiểu enum chưa có CHECK.
- D-05: `alerts.thesis_id` là `String(64)`, không FK; chưa có job kiểm tra mồ côi.
- D-08: `brief_snapshots.tickers` lưu CSV; JSON trong cột Text.
- D-10: độ dài cột ticker chưa thống nhất (`String(10)` ở portfolio/watchlist).
- D-17: `list_reviews_batch` cắt trong Python.
- D-32 / A-17: dòng thời gian thesis không lọc theo `user_id`; hai endpoint conviction trùng.
- D-18 (phần còn lại): giới hạn keyset cho timeline; `limit=10_000` ở
  `portfolio/repository.py`.
- D-26 (phần còn lại): bỏ index đơn cột `thesis_id` thừa khi index ghép đã được dùng.

**Adapter và ranh giới**

- A-14: `evaluate_outcome(decision_id)` không kiểm tra chủ sở hữu.
- A-20: luật "ngày mở khoá ở tương lai" chỉ có ở bot.
- A-21, A-22: xem bảng di chuyển ở trên.
- A-27: route import `_today_ict` riêng tư; `derivatives.py` import route `market`.
- A-28: DTO định nghĩa ngay trong file route (`portfolio`, `derivatives`, `plans`, `decisions`,
  `pretrade`).
- A-29: route sizing tự quyết định lấy giá live.
- A-34: rule tín hiệu RRG nằm trong agent AI.
- A-36: `thesis/pretrade_service.py` import repository của watchlist, portfolio, briefing.

**Giao diện:** xem "Còn mở" của Giai đoạn 3 ở trên.

**Kỹ thuật chung**

- Tách file trên 600 dòng (§3.1): còn 17 file `.py` trong `src/`, lớn nhất `bot/scheduler.py` (1 490 dòng),
  `thesis/decision_service.py` (953), `market/baserate.py` (888), `thesis/review_service.py`
  (824), `readmodel/thesis_query_service.py` (819), `bot/commands/portfolio.py` (814),
  `api/routes/thesis.py` (809), `readmodel/dashboard_service.py` (807).
- Bộ test chung chưa chạy được trên Postgres: CI Postgres chỉ chạy `tests/characterization` và
  `tests/readmodel/test_savepoint_sources.py`.
- `/claude-security` mức vừa (mục cuối của Giai đoạn 4 trong §5): chưa có kết quả ghi trong repo.
- PR chỉ sửa tài liệu nhưng chạm `src/*/README.md` của nhiều segment sẽ bị `pr-check.yml` tính
  là nhiều segment.

Không cần làm: D-29 (dashboard cũ đã gỡ), SEC-16.

