# Rà thiết kế giao diện bằng `ui-ux-pro-max` (bản đầy đủ) — 15/11/2026

> Phạm vi: đối chiếu `design-system/stock-agent/MASTER.md` (hướng C · Bằng chứng trước) với kết quả
> tra cứu của `scripts/search.py`, chấm lại 10 nhóm quy tắc cho dashboard cũ, bản mẫu C và `/app`,
> chạy pre-delivery checklist. **Chưa sửa code, chưa ghi đè MASTER.md.** Mục §6 là đề xuất chờ duyệt.

## 0. Tóm tắt

1. **MASTER.md đứng vững trước kết quả tra cứu.** Các gợi ý của `--design-system` (nền tối OLED,
   Fira Code/Fira Sans, xanh `#22C55E` làm CTA, scroll reveal GSAP) đều không phù hợp. Lý do: rớt AA ở
   theme sáng, Fira Code không có subset tiếng Việt, và trái nguyên tắc “bình tĩnh”. Bằng chứng ở §2.
2. **Tra cứu xác nhận 4 lựa chọn của MASTER:**
   - Biểu đồ chấm từng đợt thay cho box plot, vì box plot không dùng khi < 20 điểm.
   - Biểu đồ đường thay cho nến.
   - Bảng xếp dọc trên điện thoại.
   - Tôn trọng `prefers-reduced-motion`.
3. **Năm lỗi thật ở `/app` cần sửa trước khi làm màn Danh mục** (§4.3):
   - Dải 10–90% gần như vô hình: tương phản phi văn bản 1.16–1.6:1.
   - `tally` không có trạng thái “chưa đủ đợt”: 0/3 hiện thành 3 ô lỗ màu đỏ.
   - Chữ `<small>` 10.8 px.
   - Ô tìm kiếm 13 px trên điện thoại, nên iOS tự phóng to khi chạm.
   - Không đổi được theme trên điện thoại.
4. **Dashboard cũ: điểm không đổi (24 / 29 / 30 / 24 / 24).**
   - F-01…F-04 vẫn mở. Giai đoạn 0.5 chỉ sửa phần bảo mật.
   - Phát hiện mới: `--muted` chỉ đạt 3.2:1 ở theme sáng.
   - Đính chính: modal là `<dialog>` native, không phải “tự viết, không bẫy focus”.
5. **Điểm mới:** bản mẫu C 36/45 (nhóm Forms không áp dụng); `/app` 37/50.

## 1. Nguồn và cách chạy

**Skill cài trong phiên thiếu file.** `ui-ux-pro-max` cài trong phiên này chỉ có `SKILL.md`, không
có `scripts/`, `references/` hay `data/`.

**Dùng bản upstream thay thế:**

- Đã clone repo công khai `nextlevelbuilder/ui-ux-pro-max-skill`, commit `1f50119` (15/11/2026),
  vào scratchpad.
- `SKILL.md` của bản này giống hệt bản cài (`diff` rỗng). Số liệu khớp: 192 palette, 74 cặp font,
  120 quy tắc UX.
- Đã đọc lướt script trước khi chạy: chỉ đọc CSV, không gọi mạng, không chạy subprocess, chỉ ghi
  file khi có `--persist`.
- Chủ dự án đã cho phép chạy. Chạy bằng `python3 -I`, **không** dùng `--persist` / `--force` /
  `--stack`.

| # | Truy vấn | Kết quả |
|---|---|---|
| Q1 | `"fintech stock portfolio decision dashboard data-dense" --design-system --density 8 --motion 3 --variance 7` | Pattern “Enterprise Gateway” (**lệch**: đó là pattern landing page). Style “Dark Mode (OLED)”. Palette “Financial Dashboard”. Font Fira Code / Fira Sans. Motion “Scroll Reveal (Subtle)”. Spacing density 8 = `2 4 8 12 16 24 32` px (từ `--json`). |
| Q2 | `"fintech trading dashboard accessible" --domain color` | #1 Fintech/Crypto (vàng `#F59E0B` + tím); #2 Financial Dashboard (nền `#020617`, `#22C55E`, `#EF4444`) |
| Q3 | `"data-dense dashboard tabular numbers" --domain typography` | #1 “Dashboard Data” Fira Code + Fira Sans; #2 Exo + Roboto Mono; #3 Share Tech Mono + Fira Code |
| Q4a | `"probability distribution comparison" --domain chart` | #1 Choropleth, #2 Radar (**lệch**); #3 Box Plot. Thử lại bằng Q4b. |
| Q4b | `"distribution median spread" --domain chart` | Box Plot (phụ: Violin, **Beeswarm**); Scatter |
| Q4c | `"stock price time series" --domain chart` | Candlestick; Line chart |
| Q5a | `"number formatting data table" --domain ux` | Number Formatting; Table Handling; Date Formatting |
| Q5b | `"color not only indicator" --domain ux` | Color Only (High); Color Contrast (High) |
| Q5c | `"reduced motion" --domain ux` | Reduced Motion; Excessive Motion; Motion Sensitivity (đều High) |
| Q6a | `"status indicator shape not color" --domain icons` | **0 kết quả** |
| Q6b | `"status indicator" --domain icons` (thử lại) | **0 kết quả** |
| Q6c | `"trend up down arrow" --domain icons` | Phosphor `trend-up` / `trend-down` (Data) |
| Q7 | `"financial dashboard" --domain product` | Style: Dark Mode (OLED) + Data-Dense Dashboard. Phụ: Minimalism & Swiss, **Accessible & Ethical**. Màu: “Dark bg + red/green alerts + trust blue”. |
| Q8 | `"data-dense dashboard" --domain style` | Data-Dense Dashboard: sáng ✓ tối ✓, `gap 8px; padding 12px; font-size 12–14px`, sticky header |

**Về icon:** không có truy vấn icon nào khớp ý “trạng thái bằng hình dạng”. Phần icon ở §2.6 là
**khuyến nghị chung**, không có dòng dữ liệu nào làm căn cứ.

**Đọc thêm:**

- `references/quick-reference.md`: đủ 10 nhóm.
- `references/pro-rules.md`: viết cho app native/mobile. Chỉ áp dụng các mục hợp với web.

**Đo bằng Playwright:**

- Đo bản mẫu C qua `file://`, nên font rơi về fallback (kích thước gần đúng), và đo `/app` qua
  `http.server`.
- Thông số: 1440 và 390 px, sáng và tối. Đo cuộn ngang, cỡ chữ nhỏ nhất, kích thước vùng bấm,
  tương phản chữ trên nền thực.
- Tương phản token tính bằng công thức WCAG.
- Dashboard cũ do một agent con rà từ mã nguồn. Playwright cho dashboard bị chặn, nên các số về
  layout của dashboard là **suy từ CSS**, không đo.

## 2. So kết quả tra cứu với MASTER.md

### 2.1 Phong cách

| Tra cứu | MASTER | Kết luận |
|---|---|---|
| Q1/Q7: style chính “Dark Mode (OLED)”, anti-pattern “Light mode default” | Mặc định theo hệ thống, thiết kế sáng trước | **Lệch, giữ MASTER.** Ghi chú “light not-recommended” thuộc dòng style OLED. Dòng “Data-Dense Dashboard” (Q8) hỗ trợ cả sáng lẫn tối. Hướng C được duyệt cho buổi sáng và trên điện thoại. |
| Q7: style phụ “Accessible & Ethical”, “Minimalism & Swiss” | Bằng chứng trước, bình tĩnh, chữ trước màu | **Khớp.** Nên ghi tên này vào MASTER §1 để lần tra sau có từ khoá đúng. |
| Q1: pattern “Enterprise Gateway” (Contact Sales, logo khách hàng…) | 5 điểm đến, app | **Lệch, bỏ qua.** Đây là pattern landing page, không áp dụng cho app. Đúng tinh thần “verify top result identity” của Query Contract. |
| Q1 Key effects: “minimal glow (text-shadow)” | Không có hiệu ứng | **Giữ MASTER.** Glow trái nguyên tắc bình tĩnh. |

### 2.2 Màu

Tương phản đo bằng công thức WCAG:

| Màu tra cứu | Trên nền tối `#020617` | Trên trắng | Trên `--bg` sáng `#F6F5F2` | Kết luận |
|---|---|---|---|---|
| `#22C55E` (accent/CTA, Q1/Q2) | 8.85 | **2.28** | **2.09** | Không dùng. Rớt AA ở theme sáng. Dùng xanh làm CTA cũng trái MASTER §1.3 (“không dùng màu kêu gọi hành động cho mua”) và trùng nghĩa với `--up`. |
| `#EF4444` (destructive) | 5.36 | **3.76** | **3.45** | Không dùng. `--down` của MASTER đạt 5.9 / 6.3. |
| `#F59E0B` (primary Fintech, Q2) | 9.39 | **2.15** | **1.97** | Không dùng. Trùng với vàng tham chiếu `--ref` theo quy ước VN. |
| `#94A3B8` (muted) | 7.87 | **2.56** | **2.35** | Chỉ dùng được cho tối. MASTER `--text-muted` đạt 6.2–7.4. |
| Q4c candlestick `#26A69A` / `#EF5350` | — | **3.0 / 3.49** | — | Không dùng. |

**MASTER (đo lại hôm nay):**

- Mọi token chữ (`--text`, `--text-muted`, `--accent`, `--up`, `--down`, `--ref`, `--ceil`,
  `--floor`, `--warn`) ≥ 4.5:1 trên `--bg`, `--surface` và `--surface-2`, ở cả hai theme.
  - Thấp nhất: `--up` sáng trên `--surface-2` = 4.59.
- Nút primary đạt 6.3 (sáng) và 8.2 (tối). Toast lỗi đạt 5.4 và 6.9.
- → **Khớp** quy tắc `color-contrast`, `color-accessible-pairs`, `color-dark-mode` (tối dùng tông
  sáng và giảm bão hoà, không đảo màu).

**Lệch: tương phản phi văn bản.** Quy tắc `contrast-data` (đường/khối dữ liệu ≥ 3:1) và WCAG 1.4.11.
MASTER §2 có ghi “≥ 3:1 với thành phần đồ hoạ” nhưng **không có token nào đạt**:

| Token | So với `--surface` sáng / tối | Đang dùng cho |
|---|---|---|
| `--rule-strong` | 1.60 / 1.62 | viền ô tìm kiếm, viền dải 10–90%, ô tally “chưa đủ”, viền nút lọc |
| `--surface-2` | 1.16 / 1.13 | nền dải 10–90% |
| `--chart-grid` | 1.20 / 1.19 | lưới (đúng ý, theo `gridline-subtle`) |

Ứng viên cho token mới `--graphic` (§6 đề xuất 3):

- Sáng `#85827A`: 3.84 trên `--surface`, 3.52 trên `--bg`, 3.31 trên `--surface-2`.
- Tối `#6B7180`: 3.49 trên `--surface`, 3.80 trên `--bg`, 3.10 trên `--surface-2`.

**Màu giá VN:** tra cứu chỉ có cặp xanh/đỏ, không có tham chiếu, trần, sàn. Q5b “Color Only
(High): use icons/text in addition to color” **khớp** quy ước “luôn kèm ký hiệu” của MASTER. Bộ
5 màu `--up --down --ref --ceil --floor` giữ nguyên.

**Lưu ý mù màu:** ở theme sáng, `--up` và `--down` gần như cùng độ sáng (tỉ lệ 1.1:1). Người mù màu
đỏ–lục chỉ phân biệt được nhờ hình dạng (ô đặc / ô viền, tròn / thoi) và dấu `+`/`−`. MASTER đã quy
định như vậy, nên **mọi** component mới phải giữ đúng quy định này. §4.3 có một chỗ vi phạm.

### 2.3 Chữ

| Tra cứu | MASTER | Kết luận |
|---|---|---|
| Q1/Q3 #1: Fira Code (tiêu đề) + Fira Sans (thân) | Be Vietnam Pro + JetBrains Mono | **Giữ MASTER.** Theo `data/google-fonts.csv`: Fira Code **không có subset `vietnamese`**; Fira Sans, Be Vietnam Pro và JetBrains Mono đều có. Tiêu đề bằng font mono lại dễ vỡ dấu chồng (ặ, ỗ). |
| Q3 ghi chú “Code for data, Sans for labels” | Sans cho giao diện, mono `tabular-nums` cho số | **Khớp ý tưởng.** Khớp `number-tabular`. |
| Q8: chữ bảng 12–14 px | Thân 15, bảng 13, nhỏ nhất 12 | **Khớp.** |
| `readable-font-size`: thân ≥ 16 px trên điện thoại để iOS không tự zoom | Thân 15 px; ô tìm 13 px | **Lệch một phần.** Thân 15 px vẫn chấp nhận được. Riêng **ô nhập** < 16 px khiến iOS Safari tự phóng to khi focus. Đề xuất ô nhập 16 px ở ≤ 760 px. |
| `line-height` 1.5–1.75 | 1.5 | Khớp. |
| `font-scale` | 12·13·15·17·22·30·44 | Khớp (thang nhất quán). |

### 2.4 Mật độ và khoảng cách

**So sánh:**

- Tra cứu, density 8: `--space` = 2 · 4 · 8 · 12 · 16 · 24 · 32 px. Style Q8 khuyên `gap 8px;
  padding 12px`.
- MASTER: 4 · 8 · 12 · 16 · 20 · 28 · 40 px.

**Khớp:** cùng nhịp 4 px (`spacing-scale`). Bảng `num-table` đệm 12 px, đúng như Q8.

**Lệch nhỏ:**

1. Tra cứu có bậc **2 px**; MASTER không có.
   - Hậu quả: component dùng số lẻ ngoài thang. `tally` gap 3 / 5 px; `chip` gap 6 px, padding
     2 / 10 px; `.range` 5 / 8 / 18 px.
   - Đề xuất thêm `--s0: 2px` và đưa các số lẻ về thang.
2. Thẻ đệm 16–20 px, thoáng hơn style “data-dense” (12 px). Đây là chủ ý của hướng C (thẻ bằng
   chứng).
3. **MASTER tự mâu thuẫn với kế hoạch:**
   - `docs/refactor-plan-2026-11-15.md` §4.1 ghi hướng C là *Variance / Density / Motion = 7 / 7 / 3*.
   - MASTER §2 ghi *density 8*.
   - Đề xuất: ghi rõ **density 7 cho thẻ, 8 cho bảng**, hoặc chọn một số.

### 2.5 Chuyển động

| Tra cứu | MASTER | Kết luận |
|---|---|---|
| Q1 motion 3: “Scroll Reveal” GSAP 300–400 ms, kèm ScrollTrigger | Chỉ phản hồi trạng thái, 120–160 ms, không chuyển động trang trí | **Không áp dụng.** GSAP là dependency mới (CLAUDE.md yêu cầu duyệt). Hiện dần khi cuộn là trang trí, trái Q5c “Excessive Motion: animate 1–2 key elements” và nguyên tắc bình tĩnh. |
| Q5c Reduced Motion / Motion Sensitivity (High) | Tắt mọi chuyển động khi reduced-motion | **Khớp.** `/app` có quy tắc toàn cục ở `css/base.css:16-18`. |
| Checklist Q1: “hover transitions 150–300ms” | `--dur: 140ms` | Lệch không đáng kể. Giữ 140 ms. |
| `exit-faster-than-enter`, `motion-consistency` | Một token `--dur` | Đề xuất thêm `--dur-exit: 100ms` cho đóng dialog/toast khi bắt đầu có animation vào/ra. |

### 2.6 Biểu đồ và icon

| Tra cứu | MASTER | Kết luận |
|---|---|---|
| Q4b: phân phối dùng Box Plot, **nhưng “When NOT: fewer than 20 data points”**; phụ: Beeswarm | Mỗi đợt một dấu (dot plot / beeswarm) + vạch trung vị | **Khớp, và tra cứu ủng hộ lựa chọn.** Nhiều mã chỉ có 5–19 đợt (độ tin vừa/thấp). |
| Q4b a11y: “label median… directly”; fallback “statistics table + distribution summary; focus reveals same stats as hover” | Có nhãn “trung vị”; “mỗi biểu đồ có chế độ xem bảng” | Khớp yêu cầu, **chưa làm** ở `/app` (§4.3). |
| Q4c: Candlestick cho OHLC; “When NOT: accessibility-first context” → Line chart | Đường giá 2 px, không nến | **Khớp.** |
| Q4c line chart a11y: “solid/dashed/dotted line styles + direct labels”; “keyboard: focus reveals hover values” | Mức kế hoạch nét đứt có nhãn halo; crosshair + tooltip | Nhãn khớp. **Tooltip chỉ có chuột** (`charts/price.js:39-47`), chưa đạt `tooltip-keyboard`. |
| Q5a Number Formatting, Date Formatting | `core/format.js` theo vi-VN | Khớp. |
| Q5a Table Handling: “horizontal scroll or card layout” | Xếp dọc ≤ 760 px | Khớp. |
| Q6c Phosphor `trend-up/down` | Mũi tên chữ `↑ ↓ =` qua CSS `::before`; ô tìm dùng ký tự `⌕` | **MASTER chưa có quy định icon.** Đề xuất ở §6 mục 8. |

## 3. Dashboard cũ: chấm lại 5 tab

Agent con rà mã nguồn và đối chiếu từng bằng chứng của bảng §1.1 trong kế hoạch. Từ lần chấm trước
tới nay, chỉ có commit `cea1eb5` (Giai đoạn 0.5: `esc()` + CSP) chạm vào `src/api/static/dashboard`,
nên **điểm không đổi**.

| # | Nhóm | Bảng | Phái sinh | Paper | Kế hoạch & QĐ | Bối cảnh |
|---|---|---|---|---|---|---|
| 1 | Accessibility | 2 | 3 | 3 | 2 | 2 |
| 2 | Touch & Interaction | 2 | 3 | 3 | 3 | 3 |
| 3 | Performance | 2 | 3 | 3 | 2 | 2 |
| 4 | Style Selection | 3 | 3 | 3 | 3 | 3 |
| 5 | Layout & Responsive | 2 | 3 | 3 | 3 | 3 |
| 6 | Typography & Color | 2 | 2 | 2 | 2 | 2 |
| 7 | Animation | 2 | 3 | 3 | 3 | 3 |
| 8 | Forms & Feedback | 3 | 3 | 3 | 2 | 2 |
| 9 | Navigation | 3 | 3 | 3 | 2 | 2 |
| 10 | Charts & Data | 3 | 3 | 4 | 2 | 2 |
| | **Tổng / 50** | **24** | **29** | **30** | **24** | **24** |

**Mới và đính chính so với kế hoạch §1.1:**

- **Mới, Accessibility:** `--muted` = `rgba(ink, 0.52)` (`css/base/variables.css:38`).
  - Trên trắng ở theme sáng mặc định chỉ đạt **≈ 3.2:1**. Token này dùng rất rộng.
  - `--faint` (0.32) còn thấp hơn.
- **Mới, Accessibility:** theme tối có trần `#B729FE` 4.08:1 trên `#14171A` (dưới AA).
- **Đính chính:** modal là `<dialog>` native mở bằng `showModal()` (6 dialog trong `index.html`,
  `js/utils/dom.js:33`). Focus trap và trả focus do trình duyệt lo. Nhận định cũ “tự viết, không bẫy
  focus” là sai. Điểm nhóm 1 vẫn giữ vì các lỗi khác.
- **Chi tiết hoá, Animation:** 12 animation `infinite`. Quy tắc reduced-motion chỉ phủ skeleton và
  `flash-*`.
  - Chưa phủ: `hm-pulse` (`heatmap.css:392`), `rrgSpin`, `inv-shimmer` / `inv-spin`, `shimmer` của
    thesis, spin ở `utilities.css:27`.
  - Canvas RRG fade bằng `requestAnimationFrame` (`rrg-chart.js:334-340`).
- **Chi tiết hoá, Performance:** CSP cho phép cả `cdn.jsdelivr.net`. Chart.js 4.4.0 và 4.4.3 vẫn
  không có SRI.
- **Chi tiết hoá, Style:** 14 emoji trong JS, favicon là emoji (`no-emoji-icons`).

**Phát hiện cũ:**

| Mã | Trạng thái |
|---|---|
| F-01 PurgeCSS xoá class sinh động | **Còn mở.** Safelist chưa có `acc-verdict-tag--*`, `avc-*`, `dq-tag--*`, `qt-pt-prio--*`. |
| F-02 thiếu `#aiApplyModal` | **Còn mở** (`thesis-service.js:347,357`, `app.js:340,353`) |
| F-03 module nạp hai lần | **Còn mở** (`accuracy-loader.js:11-12`, `dashboard-loader.js:34-35,47`) |
| F-04 màu giá dưới AA | **Còn mở.** `hsc-tokens.css:86-90` không đổi: tăng `#21A33B` 3.30, tham chiếu `#8F7611` 4.40 trên trắng. |
| SEC-06 `innerHTML` | Đã sửa phần lớn (`cea1eb5`); 212 chỗ `innerHTML`, rà theo heuristic, không đầy đủ. |

**Đề xuất:** vì dashboard cũ sẽ gỡ dần, chỉ nên sửa nhanh F-01, F-02, F-03, F-04 và `--muted`
(một PR nhỏ, công S). Mọi việc khác dồn sang `/app`.

**Đã sửa (PR sửa nhanh dashboard cũ):** F-01, F-02, F-03, F-04 và `--muted`, kèm hai việc nhỏ:
`role` cho toast và style cho nút `disabled`.

- Sau khi sửa, màu giá và chữ phụ đạt ≥ 4.5:1 trên `n10` / `n20` / `n30` ở cả hai theme. Thấp
  nhất: giảm (tối) 4.68 trên `n30`.
- Còn mở:
  - màu biểu đồ hard-code `#22c55e` (`render-price-chart.js`, `rrg-chart.js`);
  - 12 animation `infinite` chưa có reduced-motion;
  - nút 28–32 px;
  - chữ < 12 px.
  
  Các mục này để lại cho `/app` thay thế.

## 4. Bản mẫu C và `/app`

### 4.1 Số đo (Playwright)

| | C/board | C/ticker | C/brief | `/app#/_thanh-phan` |
|---|---|---|---|---|
| Cuộn ngang 1440 / 390, sáng + tối | không | không | không | không |
| `<h1>` | **0** | 1 | 1 | 1 |
| Skip link | **không** | **không** | **không** | có |
| Chữ nhỏ nhất (HTML) | 11 (`kbd`) | 11 (`kbd`) | 11 (`kbd`) | **10.8** (`small.chg`); 11 (`kbd`) |
| Chữ trong SVG | — | 11 | — | 11 |
| Chữ dưới 4.5:1 (đã loại sai số đo ở header) | 0 | 0 | `→` ngăn bước 1.47 / 1.76 (trang trí) | 0 |
| Vùng bấm < 24 px (`web-target-size`) | link mã 22 px cao, nhưng `::after` phủ cả dòng nên **đạt** | “← Danh mục” 19 px, “Tất cả” 15 px | “xem số liệu” 18 px | `.brand` 23 px |
| Vùng bấm < 40 px trên desktop (MASTER §4) | tab 36, nút theme 32 | như board | như board, nút pha 32 | tab 36, nút theme 32 |
| Vùng bấm < 44 px trên 390 px | nút lọc 36 | link 19 / 15 | nút pha 32, “xem số liệu” 36 | 0 (trừ brand) |

### 4.2 Bản mẫu C: điểm 10 nhóm

| # | Nhóm | Điểm | Bằng chứng |
|---|---|---|---|
| 1 | Accessibility | 4 | Đạt: chữ AA ở 2 theme; `:focus-visible` toàn cục; tally `role="img"` + `aria-label`. Thiếu: board không có `<h1>` (`heading-hierarchy`); không có skip link (`skip-links`). |
| 2 | Touch | 3 | Đạt: bottom nav 56 px; ô tìm 44 px. Thiếu: nút lọc 36 px trên điện thoại; link chữ 15–19 px cao dưới 24 px (`web-target-size`); không có trạng thái `:active` (`press-feedback`). |
| 3 | Performance | 4 | Đạt: một preload; fallback dùng `size-adjust`; không dùng CDN; SVG nhẹ. Chưa đo LCP/INP. |
| 4 | Style | 4 | Nhất quán; không emoji. Trừ điểm: ô tìm dùng ký tự `⌕`; chưa có bộ icon; `backdrop-filter: blur` trang trí (`blur-purpose`); chip “Nghiêng mua/giữ” màu `--up`, sát ranh “màu kêu gọi mua”. |
| 5 | Layout | 4 | Đạt: không cuộn ngang; 3 breakpoint; safe-area. Thiếu: ô nhập 13 px (iOS zoom); dải chỉ số `.strip` cuộn ngang ẩn thanh cuộn, không focus được (`scroll-behavior`, `keyboard-nav`). |
| 6 | Typography & Color | 4 | Đạt: số tabular; toàn bộ tiếng Việt; màu giá kèm ký hiệu. Trừ điểm: `kbd` 11 px; `style="font-size:12px"` inline. Thẻ KPI “62%” **không kèm số đợt** (trái MASTER §1.1). |
| 7 | Animation | 5 | Không có animation; reduced-motion toàn cục. |
| 8 | Forms & Feedback | — | Không có form (không chấm). |
| 9 | Navigation | 4 | Đạt: 5 điểm đến; bottom nav ≤ 5; `aria-current`; “← Danh mục”. Thiếu: nav chỉ có chữ (`nav-label-icon`); nhiều `href="#"` chết. |
| 10 | Charts | 4 | Đạt: chú giải; lãi/lỗ khác cả hình lẫn màu; nhãn trực tiếp. Thiếu: bảng thay thế (`data-table`); tooltip chỉ có chuột (`tooltip-keyboard`). |
| | **Tổng** | **36/45** | |

### 4.3 `/app` (nền móng + `#/_thanh-phan`): điểm 10 nhóm

Các màn hiện là placeholder, nên đây là điểm cho **component và shell**.

| # | Nhóm | Điểm | Bằng chứng |
|---|---|---|---|
| 1 | Accessibility | 3 | Đạt: skip link; focus sang `<h1>` khi đổi route (`router.js:39`, `focus-on-route-change`); `<dialog>` native; toast `aria-live`. **Lỗi:** (a) dải 10–90% `.range`: nền `--surface-2` 1.16:1 và viền 1.6:1, gần như vô hình (`components.css:69-74`); (b) header sticky + bottom nav cố định nhưng không có `scroll-padding`, nên phần tử đang focus có thể bị che (`focus-not-obscured`, WCAG 2.2 AA); (c) toast lỗi `role="alert"` nằm trong vùng `role="status"`, có thể đọc hai lần (`feedback.js:6-20`); (d) skeleton có `aria-label` trên `div` không có role, nên nhãn bị bỏ qua (`state-view.js:7`); (e) mũi tên `::before` “↑ ” bị trình đọc màn hình đọc, trong khi dấu `+`/`−` đã đủ nghĩa. |
| 2 | Touch | 4 | Đạt: nút 44 px trên điện thoại; bottom nav 56 px. Thiếu: desktop tab 36 px / nút theme 32 px, thấp hơn quy định 40 px của MASTER; biểu đồ giá chưa có `touch-action`, chạm-kéo để xem giá sẽ xung đột với cuộn trang. |
| 3 | Performance | 4 | Đạt: route nạp lười (`import()`); một file CSS; một preload. Thiếu: `autoRender` vẽ lại cả SVG ở mỗi tick `ResizeObserver`, không throttle (`debounce-throttle`); PurgeCSS chưa chạy. |
| 4 | Style | 4 | Như bản mẫu: ký tự `⌕`, blur trang trí, chưa có bộ icon. |
| 5 | Layout | 4 | Không cuộn ngang ở cả 4 tổ hợp. **Thiếu:** (a) ô tìm 13 px trên điện thoại, iOS zoom; (b) ≤ 760 px ẩn `.scheme`, **không còn cách đổi theme trên điện thoại**; (c) `.strip` như bản mẫu; (d) mới dùng 1 trong 3 breakpoint (1180 chưa có). |
| 6 | Typography & Color | 3 | **Lỗi:** `<small class="chg">` trong bảng = 13 × 0.833 = **10.8 px** < 12 px (`components-demo.js:37`); `kbd` 11 px; chữ SVG 11 px (`charts/*.js`). KPI “62%” trong demo không kèm số đợt (`components-demo.js:30`, trái MASTER §1.1). |
| 7 | Animation | 5 | Một token `--dur`; reduced-motion toàn cục; skeleton tĩnh (không shimmer, đúng tinh thần bình tĩnh). |
| 8 | Forms & Feedback | 3 | Đạt: `state-view` đủ 4 trạng thái kèm “Thử lại”. Thiếu: toast lỗi tự tắt sau 4 s, người dùng có thể không kịp đọc (`toast-dismiss` chỉ áp dụng cho toast thông tin); tìm kiếm Enter với chuỗi không hợp lệ không có phản hồi (`error-feedback`); chưa có mẫu nút đang gửi (`loading-buttons`, `submit-feedback`). |
| 9 | Navigation | 4 | Đạt: deep link `#/ma/:ticker`; phím `/` và `g h…`; `aria-current`. Thiếu: nav không có icon (`nav-label-icon`); chưa giữ vị trí cuộn khi quay lại (`state-preservation`, việc của Giai đoạn 3). |
| 10 | Charts | 3 | **Lỗi:** (a) `tally()` không có trạng thái “không đủ” (< 5 đợt): `tally(0, 3)` vẽ 3 ô viền `--down` (= “3 đợt lỗ”), trong khi bản mẫu dùng ô viền trung tính. Class `.n` có trong CSS nhưng không dùng (`evidence.js:8-15`). (b) Hơn 30 đợt thì cắt về 30 ô nhưng **không ghi chú gộp** như MASTER §4 yêu cầu. (c) `episodes.js:31` lấy `vals[floor(n/2)]` làm trung vị, sai với n chẵn; nên lấy trung vị từ API thay vì tự tính ở client. (d) Không có bảng thay thế; tooltip chỉ có chuột. (e) Chú giải “● lãi · ◇ lỗ” dùng ký tự màu chữ thường, không khớp với dấu thật trên biểu đồ. |
| | **Tổng** | **37/50** | |

## 5. Pre-delivery checklist

`references/pro-rules.md` viết cho app native. Các mục đặc thù native (Dynamic Type, haptic, logo
thương hiệu) đánh “—”. Cột MASTER §7 lặp lại checklist của dự án.

| Mục | Bản mẫu C | `/app` |
|---|---|---|
| **Process** | | |
| Chỉ chạy truy vấn liên quan | ✓ (§1) | ✓ |
| Đã rà `quick-reference` §1–§3 | ✓ | ✓ |
| Thử 375/390 px và **ngang** | 390 ✓ · ngang ✗ (chưa thử) | 390 ✓ · ngang ✗ |
| Reduced-motion; cỡ chữ hệ thống lớn nhất | ✓ · ✗ chưa thử phóng 200% | ✓ · ✗ chưa thử |
| Tương phản tối kiểm riêng | ✓ | ✓ |
| Vùng chạm ≥ 44 px, không bị safe-area che | ✗ nút lọc 36, link 15–19 px | ✓ trên điện thoại |
| **Visual quality** | | |
| Không emoji làm icon | ✓ | ✓ |
| Một bộ icon nhất quán | ✗ chưa có bộ icon | ✗ |
| Trạng thái nhấn không làm xê dịch layout | ✓ | ✓ |
| Chỉ dùng token màu | ✗ inline `style=` ở 3 file | ✓ (một `style.minWidth` ở demo) |
| **Interaction** | | |
| Phản hồi khi nhấn | ✗ chỉ có hover | ✗ chỉ có hover |
| Token thời lượng chung | ✓ | ✓ `--dur` |
| Trạng thái disabled rõ | — | ✓ `.btn[disabled]` |
| Thứ tự focus = thứ tự nhìn; nhãn mô tả | ✓ | ✓ |
| Không xung đột cử chỉ | ✓ | ✗ biểu đồ giá thiếu `touch-action` |
| **Light / Dark** | | |
| Chữ chính và phụ ≥ 4.5:1 ở cả hai theme | ✓ | ✓ |
| Viền và trạng thái phân biệt được ở cả hai theme | ✗ `--rule-strong` 1.6:1 | ✗ như C; dải 10–90% 1.16:1 |
| Scrim của dialog đủ đậm | — | ✓ `#0005` / `#000a` (chưa đo trên nền thật) |
| Đã thử cả hai theme | ✓ | ✓ |
| **Layout** | | |
| Safe-area cho bottom nav | ✓ | ✓ |
| Nội dung không bị thanh cố định che | ✓ `padding-bottom: 96px` | ✓ khi cuộn · ✗ khi focus (thiếu `scroll-padding`) |
| Nhịp 4/8 px | ✗ 3, 5, 6, 10 px lẻ | ✗ như C |
| Độ dài dòng đọc được | ✓ `.story` 62ch | ✓ placeholder 62ch |
| **Accessibility** | | |
| Icon trang trí `aria-hidden` | ✓ | ✓ (`⌕`) · ✗ mũi tên `::before` |
| Ảnh/biểu đồ có nhãn | ✓ | ✓ |
| Form có nhãn và lỗi | — | ✓ ô tìm có nhãn ẩn |
| Màu không phải tín hiệu duy nhất | ✓ | ✗ `tally` 0/3 hiện như “lỗ” |
| Thanh sticky không che focus | ✗ | ✗ |
| Có thay thế cho thao tác kéo | — | ✗ tooltip biểu đồ |
| **MASTER §7** | | |
| Sáng + tối, 1440 + 390, không cuộn ngang | ✓ | ✓ |
| Bàn phím: tab, focus thấy được, Esc | ✓ | ✓ (dialog native) |
| Không `innerHTML` thô | — | ✓ |
| Tương phản ≥ 4.5 chữ / ≥ 3 đồ hoạ | ✓ / ✗ | ✓ / ✗ |
| Đủ 3 trạng thái tải / rỗng / lỗi | — | ✓ |
| Safelist + `?v=` | — | ✓ (chưa có class sinh động) |

## 6. Đề xuất cập nhật MASTER.md (chưa ghi, chờ duyệt)

Thứ tự theo mức ưu tiên. “Sửa code” nghĩa là PR giao diện riêng, sau khi MASTER được duyệt.

1. **Ghi chú nguồn (đầu file).**
   - Thay đoạn “skill… không có `search.py`… viết tay” bằng: “đã đối chiếu với `search.py` (upstream
     `1f50119`) ngày 15/11/2026, xem `docs/design/review-ui-ux-pro-max-2026-11-15.md`”.
   - Ghi rõ các gợi ý bị bác: OLED tối mặc định, Fira, `#22C55E`, GSAP scroll reveal. Lý do ở §2.
2. **Design Dials (§2 Kích thước).** Sửa mâu thuẫn với kế hoạch §4.1: *density 7 cho thẻ, 8 cho
   bảng* (hoặc một số do anh/chị chọn).
3. **Token mới `--graphic`** (sáng `#85827A`, tối `#6B7180`, ≥ 3:1 trên `--bg` / `--surface` /
   `--surface-2`).
   - Quy tắc: thành phần đồ hoạ mang thông tin và viền ô nhập dùng `--graphic`. `--rule` /
     `--rule-strong` chỉ dùng cho đường phân cách trang trí.
   - Áp dụng cho: dải 10–90%, ô tally “không đủ”, `chip--none`, viền ô tìm và nút lọc.
   - Căn cứ: `contrast-data`, WCAG 1.4.11.
4. **Spacing.** Thêm `--s0: 2px` (theo thang density 8 của Q1). Cấm số lẻ ngoài thang trong
   component.
5. **Chữ.**
   - “Nhỏ nhất 12 px” áp dụng cả cho `<small>`, `kbd` và chữ trong SVG.
   - Ô nhập ≥ 16 px ở ≤ 760 px (`readable-font-size`, tránh iOS zoom).
6. **Component (§4):**
   - `tally` có **3 trạng thái**:
     - < 5 đợt: ô viền đứt `--graphic`, `aria-label` “N đợt — chưa đủ để kết luận”.
     - 5–30 đợt: 1 ô = 1 đợt.
     - > 30 đợt: gộp, kèm chú thích “1 ô ≈ k đợt”.
   - KPI có xác suất **bắt buộc** kèm tần suất (“18/29 đợt”) như nguyên tắc §1.1.
   - Toast lỗi không tự tắt (có nút Đóng). Toast thông tin 4 s. Hai vùng live tách riêng
     (`status` / `alert`).
   - Nút: thêm trạng thái `:active` và trạng thái “đang gửi” (disabled + chữ “Đang lưu…”).
   - Desktop: tab, nút theme và nút pha ≥ 40 px như quy tắc hiện có, **hoặc** hạ quy tắc về 36 px.
     Đề xuất giữ 40 px.
7. **Biểu đồ (§5):**
   - Ghi rõ phân phối tiền lệ = **dot plot / beeswarm**, không dùng box plot vì box plot không dùng
     khi < 20 đợt (Q4b).
   - Trung vị lấy từ API (readmodel), không tự tính ở client.
   - Mọi tooltip phải tới được bằng bàn phím: focus vào biểu đồ, phím ← → di chuyển, có
     `aria-live` đọc giá trị (Q4c, `tooltip-keyboard`).
   - Mỗi biểu đồ có tóm tắt chữ (`screen-reader-summary`) và nút “Xem dạng bảng”.
   - Chữ trục ≥ 12 px.
   - Biểu đồ có tương tác đặt `touch-action: pan-y`.
8. **Icon (mục mới).** Tra cứu không có dòng khớp; đây là khuyến nghị chung.
   - Mũi tên giá giữ dạng chữ nhưng ẩn khỏi trình đọc màn hình: `content: "↑ " / ""`.
   - Icon giao diện (tìm kiếm, đóng, 5 mục bottom nav) dùng **một** bộ SVG inline, nét 1.5 px,
     24 px, tự host.
   - Phosphor (Q6c) là một lựa chọn nhưng là dependency mới, nên **cần anh/chị duyệt**. Cách
     không thêm dependency: vẽ tay khoảng 8 icon.
   - Bottom nav: icon + chữ (`nav-label-icon`).
9. **Bố cục (§6):**
   - Đổi theme phải có trên điện thoại, ví dụ một mục trong menu hoặc ở cuối trang “Hôm nay”.
   - `html { scroll-padding-top: <cao header>; scroll-padding-bottom: 72px }` để focus không bị che.
   - `.strip` không dùng cuộn ngang ẩn: ở ≤ 760 px rút gọn còn 2 chỉ số, hoặc cho xuống dòng.
   - Mỗi màn có đúng một `<h1>`.
   - Bỏ `backdrop-filter` trang trí ở header, dùng nền đặc `--bg`.
10. **Chuyển động (§2).** Thêm `--dur-exit: 100ms`. Ghi rõ: không dùng GSAP, không có hiệu ứng hiện
    dần khi cuộn.
11. **Câu hỏi cho chủ dự án: màu chip “Nghiêng mua”.**
    - Hiện chip dùng `--up` (xanh). Nguyên tắc §1.3 cấm “màu kêu gọi hành động cho mua”.
    - Phương án A (đề xuất): chip gợi ý luôn dùng chữ thường `--text-muted`, chỉ khác **hình chấm**
      (tròn / vuông / viền đứt). Màu xanh/đỏ dành cho dữ liệu giá và lãi/lỗ đã xảy ra.
    - Phương án B: giữ như hiện tại.
12. **Checklist §7, thêm 4 mục:**
    - Thử xoay ngang.
    - Phóng chữ 200%.
    - Thử phần tử focus không bị header/bottom nav che.
    - Thành phần đồ hoạ ≥ 3:1 (đo bằng script).

### Quyết định của chủ dự án (15/11/2026)

- **Mục 2:** density **8**, áp dụng cho cả thẻ lẫn bảng.
- **Mục 8:** dùng bộ icon **Phosphor** (`@phosphor-icons/core` 2.1.1, MIT).
  - Chép từng SVG weight `regular` vào `src/api/static/app/icons/` kèm `LICENSE`.
  - Không thêm thư viện JS, không dùng CDN.
- **Mục 11:** chip gợi ý dùng **màu trung tính**, chỉ khác hình chấm.

MASTER.md đã cập nhật theo 3 quyết định trên và các mục 1–12 còn lại của §6.

## 7. Việc tiếp theo

1. Duyệt hoặc chỉnh các mục ở §6, đặc biệt mục 2 (density), mục 8 (icon / dependency) và mục 11
   (màu chip).
2. Sau khi duyệt:
   - **PR 1, design-system:** cập nhật MASTER.md, một segment.
   - **PR 2, frontend `/app`:** sửa 5 lỗi ở §4.3: `.range`, `tally`, chữ 10.8 px, ô nhập 16 px,
     đổi theme trên điện thoại. Thêm `scroll-padding` và token `--graphic`. Tăng `?v=`.
     **Đã làm** cùng nhánh này.
     - Đo lại bằng Playwright ở 1440/390 px, sáng/tối: không cuộn ngang; chữ nhỏ nhất 12 px; không
       có chữ nào dưới 4.5:1; không có vùng bấm nào dưới 40 px.
     - Đồ hoạ đạt 3.84 (sáng) / 3.49 (tối).
     - Tally 0/3 không còn ô “lỗ”.
   - **PR 3, dashboard cũ (tuỳ chọn):** F-01…F-04 + `--muted`.
