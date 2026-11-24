# Thiết kế: "Câu chuyện có tiền lệ" — app gần gũi cho nhà đầu tư cá nhân

Ngày: 24/11/2026 · Trạng thái: chờ chủ dự án duyệt · Nguồn: buổi brainstorming cùng ngày.

## 1. Ý định và lý do

Chủ dự án là nhà đầu tư không chuyên, tự nhận **quyết định theo cảm tính, đôi khi nghe người khác
mách, hay bị FOMO**, chưa có kinh nghiệm tự nhìn lại lịch sử. App hiện đưa ra nhiều con số đúng
(xác suất 60 phiên, percentile P/E, drawdown, độ tin cậy…) nhưng **đọc xong không đọng lại gì,
không có gì đủ nổi bật để nhớ hay hành động**. Đợt glossary (Bước 3) giải nghĩa từng con số —
chưa đủ, vì hiểu định nghĩa không cho biết *điều gì đáng chú ý*.

App cần đóng vai **một người bạn bình tĩnh có trí nhớ tốt**: xuất hiện đúng lúc sắp hành động theo
cảm xúc, không bảo "đừng mua", mà kể *lần trước tình huống y như vậy thì chuyện gì đã xảy ra* —
với cả lịch sử của mã lẫn lịch sử quyết định của chính chủ dự án.

**Bối cảnh dùng:** chủ yếu điện thoại, đôi khi máy tính. Từ lúc nghe mách đến lúc đặt lệnh thường
**khoảng 30 phút**. Phần đang dùng: bảng Danh mục & watchlist, Thị trường, Phái sinh VN30F + giả
lập. Ít/không dùng: Hôm nay, Kế hoạch (đèn), Nhật ký quyết định, Thuật ngữ, lệnh Discord.

## 2. Mục tiêu, không làm, phản mục tiêu

**Mục tiêu** — app trả lời ba câu hỏi đời thường, mỗi câu bằng tiền lệ:

1. **"Mã người ta vừa mách có đáng không?"** — kiểm tra một mã bất kỳ (kể cả mã lạ) trên điện
   thoại, đọc xong trong 1–2 phút.
2. **"Mấy mã mình đang giữ / theo dõi thế nào?"** — bảng Danh mục & watchlist kể chuyện thay vì
   hàng cột chỉ số.
3. **"Thị trường / VN30 đang ở tình huống nào so với trước đây?"** — Thị trường và Phái sinh cùng
   cách kể.

Đơn vị thông tin chính là **câu chuyện ngắn có tiền lệ**, không phải con số. Ví dụ đích:

```
Hiện tại:  FPT · P(lãi 60p) 64% · n=14 · P/E pct 18 · DD −22% (pct 85)

Hướng mới: FPT đang rẻ hơn 4/5 thời gian 10 năm qua và đã giảm 22% từ đỉnh.
           14 lần trước rơi vào cảnh tương tự (gần nhất: tháng 3/2023),
           9 lần giá cao hơn sau 3 tháng; lần xấu nhất giảm thêm 12% rồi mới hồi.
           → Anh/chị đang lỗ 8%, vẫn trong mức thường gặp của các lần đó.
```

Hai loại lịch sử tham chiếu:
- **Lịch sử của mã:** các lần mã đó ở tình huống giống bây giờ (đã có: baserate analogs,
  `stats.*`).
- **Lịch sử của chính chủ dự án:** quyết định đã ghi (nhật ký quyết định được tự ghi từ lệnh thật
  FIFO, Bước 2G; `stats.decisions`). Ví dụ: "5 lần mua đuổi gần nhất của anh/chị, 4 lần lỗ."

**Không làm (đợt này):**
- Không dự báo, không khuyên mua/bán (giữ nguyên tắc cũ; `stats.language` vẫn là cổng câu chữ).
- Không đổi công thức tính hiện có → **không đổi golden** của `tests/characterization`.
- Không xoá tính năng: Hôm nay, Kế hoạch, Nhật ký, Thuật ngữ **ẩn vào mục "Thêm"**, backend và
  lịch Discord giữ nguyên (chủ dự án đã chốt).
- Không chuyển Decimal (Q4 vẫn hoãn). Không thêm dependency.
- *(Quyết định của tôi)* Không làm thông báo đẩy / cảnh báo thời gian thực, không theo dõi nguồn
  "mách" (mạng xã hội). Discord chưa đổi ở đợt này.

**Phản mục tiêu** — coi là thất bại dù chạy đúng:
- Lại thành một bức tường số, chỉ đổi chỗ đặt.
- Câu chuyện nghe như dự báo hay giục ("sắp hồi", "cơ hội", "nên vào").
- Gây hồi hộp: nhấp nháy, đếm ngược, màu báo động liên tục, gamification (MASTER.md "bình tĩnh").
- Kể chuyện mà không nói **số lần tiền lệ** và **lần gần nhất**, hoặc giấu khi mẫu nhỏ.
- Câu chuyện chính phụ thuộc AI (chậm, tốn tiền, có thể trống hoặc sai số).

## 3. Ràng buộc (từ CLAUDE.md, giữ nguyên)

- Modular monolith; `api`/`bot` là adapter mỏng; đọc cho giao diện ở `readmodel` (một query tổng
  hợp mỗi màn); `stats` thuần (contract `stats-pure`); 11 contract import-linter chặn merge,
  không thêm `ignore_imports`.
- Mỗi PR ≤ 2 segment; PR backend không trộn với PR giao diện.
- AI chỉ qua `AIClient`/`ai/agents`; explain được cache, pretrade thì không.
- Frontend: vanilla ES modules, `html``+render()`, không inline script; màu giá VN luôn kèm dấu/chữ;
  checklist MASTER.md §7 (sáng/tối, 1440 + 390 px, bàn phím, reduced-motion, tải/rỗng/lỗi).
- Tiếng Việt có dấu trên giao diện; thuật ngữ chứng khoán theo `docs/glossary.md`.

## 4. Các cách đã cân nhắc

| Cách | Mô tả | Đánh đổi |
|---|---|---|
| A. Khuôn câu, máy điền số | Chọn 2–3 điều đáng chú ý từ thống kê đã có, điền vào câu mẫu | Số luôn đúng, test được, tức thì, miễn phí; câu văn hơi khuôn |
| B. AI kể chuyện | Đưa số liệu cho Perplexity viết đoạn văn | Văn tự nhiên; tốn tiền + 5–15 s mỗi lần, có thể sai số/lỡ lời dự báo, trống khi AI lỗi/hết ngân sách, pretrade không cache được |
| **C. A làm nền + AI tuỳ chọn** | Câu chuyện chính theo A; nút "Kể kỹ hơn" dùng lại `POST /api/v2/explain` | **Chủ dự án chọn.** Người hay FOMO cần câu trả lời chắc chắn và có ngay trong 30 phút; AI chỉ tốn tiền khi được bấm |

## 5. Thiết kế

### 5.1 Mô hình "câu chuyện" (Story)

Mỗi câu chuyện là một bản ghi có cấu trúc, văn bản sinh từ khuôn:

- `kind` — loại chuyện (danh mục ban đầu ở 5.2).
- `headline` — 1 câu đời thường, ≤ ~120 ký tự, không thuật ngữ khó (cấp "Cơ bản").
- `evidence` — bắt buộc: số lần tiền lệ `n`, ngày **lần gần nhất** tương tự, kết cục thường gặp
  (vd "9/14 lần giá cao hơn sau 3 tháng"), **trường hợp xấu nhất**, cờ `small_sample` khi n < 30
  (theo `stats.report`).
- *(Quyết định của tôi, sau builder check)* **Một nguồn bằng chứng duy nhất cho mỗi mã:**
  `n`, "lần gần nhất" và "xấu nhất" của chuyện cấp mã đều lấy từ `market.baserate`
  (`BaseRateReport.analogs`: `entry_date`, `max_drawdown`; tầm 60 phiên) — cùng nguồn với bảng
  Danh mục hiện tại, nên một thẻ không bao giờ có hai con số "n lần" khác nhau. Các hàm `stats.*`
  ở 5.2 chỉ dùng để quyết định **điều gì đáng chú ý** (headline), không cấp `n`.
- "Xấu nhất" = mức sụt sâu nhất **dọc đường** trong số các lần tiền lệ (`max_drawdown`), viết
  không giả định đã hồi: "có lần giảm thêm tới 12% trong 3 tháng sau đó".
- `personal` — `true` nếu dựa trên quyết định của chính chủ dự án.
- `numbers` — các số nguồn (để "Xem số liệu" và để gửi cho explain).
- Tầm thời gian nói bằng lời: 20 phiên = "khoảng 1 tháng", 60 phiên = "khoảng 3 tháng".

Mỗi mã có **tối đa 3** câu chuyện, xếp theo mức đáng chú ý. Không có gì bất thường → **một dòng
bình tĩnh** ("Không có gì khác thường so với lịch sử của mã"), không bịa chuyện cho đủ.

### 5.2 Danh mục loại chuyện ban đầu (đều dùng hàm `stats` đã có)

| `kind` | Khi nào kể | Nguồn |
|---|---|---|
| `hot_run` — tăng nóng | Lợi nhuận ~1 tháng ở mức cực đoan so với chính mã | `extremes`, `conditions.return_over` + `returns` |
| `deep_drop` — giảm sâu | Drawdown hiện tại ở percentile cao | `drawdown` |
| `cheap_dear` — rẻ/đắt so với chính nó | Định giá P/E hoặc P/B ≤ P20 / ≥ P80 (10 năm, PIT) | `valuation` |
| `wild` — dao động bất thường | Biến động ở mức "cao" | `volregime` |
| `my_position` — vị thế của tôi | Đang nắm: lỗ/lãi hiện tại so với mức sụt thường gặp của tiền lệ | baserate `typical_drawdown` + vị thế |
| `my_habit` — thói quen của tôi | Mã đang tăng nóng **và** chủ dự án có ≥ 3 lệnh "mua đuổi" trong quá khứ (mọi mã) → kết cục của *các lệnh đó* | nhật ký lệnh + nến đã lưu |
| `hard_exit` — khó thoát | Chỉ với **vị thế đang nắm**: số phiên để thoát vị thế lớn | `liquidity` |
| Thị trường | VN-Index / độ rộng ở mức cực đoan | `breadth`, `extremes`, `market_regime` |
| Phái sinh | Basis VN30F, VN30 ở mức cực đoan | `derivatives_screen` (basis vs lịch sử, tiền lệ VN30) |

Thứ tự ưu tiên *(quyết định của tôi)*: `my_habit` → `my_position` → `hot_run`/`deep_drop` →
`hard_exit` → `cheap_dear` → `wild`. Lý do: chuyện của chính mình và chuyện chạm vào tiền đang
nắm là thứ đáng nhớ nhất với người hay FOMO.

"Mua đuổi" *(quyết định của tôi, builder có thể chỉnh ngưỡng)*: lệnh mua tại ngày lợi nhuận 20
phiên trước đó của mã ≥ P90 lịch sử của chính mã tính đến ngày đó (không nhìn tương lai).

`my_habit` v1 *(quyết định của tôi)*: chỉ một thói quen — mua đuổi; đếm trên **mọi mã** chủ dự án
từng mua ("5 lần mua đuổi gần nhất của anh/chị, 4 lần lỗ"); kết cục mỗi lệnh = thay đổi giá 60
phiên sau ngày mua (hoặc tới hôm nay nếu chưa đủ 60 phiên, ghi rõ), **gồm cả lệnh còn mở** — không
dùng P&L đã chốt vì phần lớn lệnh FOMO có thể chưa bán. Danh sách lệnh mua đã gắn cờ tính một lần
mỗi ngày giao dịch và cache theo ngày (số lệnh nhỏ, nến đã có trong `candle_store`); chỉ hiện ở
mã đang tăng nóng để nó đúng lúc, không lặp ở mọi thẻ.

`hard_exit` v1 không có ô nhập khối lượng ở "Kiểm tra mã" (giữ màn kiểm tra chỉ một thao tác).

### 5.3 Đặt ở đâu trong code

- **`src/stats/stories.py` (mới, thuần):** nhận **đầu vào nguyên thuỷ** (dataclass/Pydantic định
  nghĩa trong chính `stories.py`: số đo hiện tại + percentile, danh sách tiền lệ
  `(entry_date, ret, max_drawdown)`, vị thế, các lệnh mua đã gắn cờ) → danh sách `Story` đã xếp
  hạng. `readmodel` chuyển `BaseRateReport` và report `stats.*` sang đầu vào này (vì `stats-pure`
  cấm import `market`). Khuôn câu tiếng Việt ở đây, mọi câu qua
  `stats.language.check_plain_language`. Không I/O → test thuần, có test khoá output khuôn câu.
- **`market`:** nạp dữ liệu cho mã lạ đã có sẵn (`candle_store` tải trọn lịch sử lần đầu; pretrade
  đã kiểm tra được mã bất kỳ). Không cần thay đổi, trừ nếu builder thấy thiếu đầu vào.
- **`readmodel`:** `board_screen` thêm `stories` cho mỗi dòng; `ticker_screen` thêm khối
  `stories` ở đầu (đây cũng là kết quả của "Kiểm tra mã"); `market_screen`, `derivatives_screen`
  thêm `stories` cấp thị trường. Dùng SAVEPOINT/partial như các nguồn tuỳ chọn khác — lỗi chuyện
  thì mất khối chuyện, không mất màn.
- **`api`:** DTO v2 `StoryOut` (trong `api/dto/v2`), trả qua `/api/v2/screens/*` sẵn có. "Kể kỹ
  hơn" = `POST /api/v2/explain` với `kind="story"` và `numbers` của chuyện (agent hiện chấp nhận
  `kind` bất kỳ, có cache) — không cần route mới.

### 5.4 Giao diện (`/app`, điện thoại trước)

Điều hướng dưới (5 mục): **Danh mục · Kiểm tra mã · Thị trường · Phái sinh · Thêm**. Route mặc
định đổi từ `#/hom-nay` sang `#/danh-muc`. Thanh trên máy tính cùng thứ tự.

- **Thêm** (`#/them`, mới): danh sách liên kết tới Hôm nay, Kế hoạch (+ Nhật ký & Kiểm chứng),
  Thuật ngữ. Các màn đó giữ nguyên.
- **Kiểm tra mã** (`#/kiem-tra`, mới): ô nhập mã to, dùng `search-box` sẵn có (cho phép mã ngoài
  danh sách đã biết); bên dưới là các mã đã kiểm tra gần đây (localStorage, chỉ là tiện ích, có
  try/catch). Chọn mã → `#/ma/X`. Lần đầu với mã lạ hiển thị "Đang tải lịch sử giá lần đầu, có
  thể mất chừng 10–20 giây" (không đếm ngược). *(Quyết định của tôi)* Tải đồng bộ trong chính lệnh
  GET màn hình (giữ quy tắc một lệnh gọi mỗi màn; 30 phút là đủ rộng); client chờ tối đa ~30 s.
  "Mã lạ" = mã niêm yết có trong `SymbolRegistry` (danh sách sàn ~3000 mã); mã không có trong
  registry vẫn trả 404 với thông điệp "Không tìm thấy mã" — không mở rộng registry ở đợt này.
  Builder cần kiểm tra danh sách sàn có nạp được ở production; nếu không, đó là việc của `market`
  trong một PR riêng.
- **Chi tiết mã** (`#/ma/X`): khối câu chuyện lên đầu; mỗi chuyện có "Xem số liệu" (mở thẻ Base
  rate/số hiện có) và "Kể kỹ hơn" (AI, ẩn khi AI lỗi). Nút "Theo dõi mã này" cho mã chưa theo dõi
  (dùng `watch-dialog` sẵn có). Phần biểu đồ, kế hoạch, nhật ký giữ phía dưới.
- **Danh mục:** mỗi mã là một thẻ: tên, giá, lãi/lỗ (màu VN + dấu), rồi **headline chuyện đáng chú
  ý nhất** + "n lần · gần nhất tháng/năm". Bảng số cũ giữ được dưới dạng chế độ xem phụ trên máy
  tính *(quyết định của tôi; builder có thể bỏ nếu thừa)*.
- **Thị trường / Phái sinh:** 1–3 câu chuyện cấp thị trường ở đầu màn; phần còn lại giữ nguyên.

```
┌───────────────────────────────────────────┐
│  [ Nhập mã vừa nghe mách…        🔍 ]     │
│  FPT  −8,0%  Đang lỗ 8%, vẫn trong mức    │
│       thường gặp · 14 lần · gần nhất 3/2023│
│  HPG  +25%/tháng. 6 lần trước như vậy,    │
│       4 lần trả lại phần lớn sau ~3 tháng │
├───────────────────────────────────────────┤
│ Danh mục · Kiểm tra mã · Thị trường · Phái sinh · Thêm │
└───────────────────────────────────────────┘
```

Theo `stock-ui`: một store + một lệnh gọi `/api/v2/screens/*` mỗi màn; component mới
`story-card.js` trong `js/components`; class sinh động vào `purgecss_safelist.json`; tăng `?v=`.

### 5.5 Hiệu năng mục tiêu *(quyết định của tôi)*

- Danh mục trên điện thoại: ≤ 3 s khi cache ấm. Báo cáo thống kê đã có LRU/TTL cache; chuyện chỉ
  là bước ghép rẻ sau đó.
- Mã lạ lần đầu: ≤ ~20 s, có trạng thái đang tải; lần sau như mã quen.

### 5.6 Chia PR (gợi ý, mỗi PR ≤ 2 segment)

1. `stats/stories.py` + test (chỉ `stats`).
2. `readmodel` + `api` DTO: stories trong board/ticker screen.
3. UI: điều hướng mới, màn Thêm, Kiểm tra mã, thẻ chuyện ở Danh mục và Chi tiết mã.
4. `readmodel` + `api`: stories cho Thị trường, Phái sinh; UI tương ứng ở PR kế.
5. "Kể kỹ hơn" (UI + `kind="story"`; prompt chỉ chỉnh nếu cần).

### 5.7 Thành công trông như thế nào

- Mở một mã trên điện thoại, trong ≤ 2 phút chủ dự án nói lại được: điều đáng chú ý nhất, lần gần
  nhất tương tự là khi nào và kết cục ra sao.
- Trước một lệnh mua theo lời mách, app cho thấy ít nhất một chuyện tiền lệ (hoặc nói rõ "không có
  gì khác thường").
- Không câu nào lọt bộ lọc dự báo; characterization không đổi.

## 6. Để lại cho builder

- Ngưỡng cụ thể (percentile, n tối thiểu để kể `my_habit`), cách hoà khi cùng mức ưu tiên.
- Câu chữ cụ thể của từng khuôn (gửi chủ dự án duyệt bằng ảnh chụp màn hình ở PR UI).
- Cách cache/tính trước câu chuyện nếu đo thấy chậm.
- Bố cục chi tiết theo MASTER.md (hướng C · Bằng chứng trước).
