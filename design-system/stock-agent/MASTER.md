# stock-agent — Design System MASTER

> **Nguồn sự thật cho mọi quyết định giao diện.** Trang trong `pages/<màn>.md` (nếu có)
> được ưu tiên hơn file này cho riêng màn đó.
> Hướng đã chọn: **C · Bằng chứng trước** (duyệt 15/11/2026).
> Bản mẫu tham chiếu: `docs/design/redesign/c-bang-chung/`.
>
> **Ghi chú nguồn:**
>
> - Bản đầu viết tay theo bảng 10 nhóm của `ui-ux-pro-max`.
> - Ngày 15/11/2026 đã đối chiếu với `scripts/search.py` (upstream `1f50119`), truy vấn
>   `"fintech stock portfolio decision dashboard data-dense" --design-system --density 8 --motion 3 --variance 7`.
>   Kết quả và lý do giữ / đổi ở `docs/design/review-ui-ux-pro-max-2026-11-15.md`.
> - Gợi ý **đã bác**: nền tối OLED làm mặc định; Fira Code / Fira Sans (Fira Code không có subset
>   tiếng Việt); xanh `#22C55E` làm CTA (2.28:1 trên trắng); scroll reveal bằng GSAP.
> - Style tham chiếu khi tra cứu lại: **Accessible & Ethical**, **Minimalism & Swiss**,
>   **Data-Dense Dashboard**.

## 1. Nguyên tắc sản phẩm

1. **Bằng chứng trước, kết luận sau.**
   - Luôn hiện số đợt tiền lệ dưới dạng tần suất tự nhiên (“9/14 đợt có lãi”) trước, rồi mới đến
     %.
   - Không bao giờ hiện xác suất mà thiếu số đợt và mức nền của chính mã.
   - Áp dụng cả cho thẻ KPI: “62%” phải đi kèm “18/29 đợt”.
2. **Thể hiện sự không chắc chắn.**
   - Dùng khoảng 10%–90% kèm trung vị, không dùng một con số đơn lẻ.
   - Gắn nhãn độ tin cậy: cao (≥ 20 đợt) / vừa (10–19) / thấp (5–9) / không đủ (< 5).
3. **Bình tĩnh.**
   - Không nhấp nháy khi giá đổi, không đếm ngược, không huy hiệu hay gamification.
   - Không dùng màu kêu gọi hành động cho “mua”. Chip gợi ý thống kê luôn trung tính (§4).
   - Hiện giờ của số liệu (“số liệu lúc 14:05”).
4. **AI chỉ diễn giải.**
   - Mọi đoạn AI có nhãn “AI diễn giải” kèm liên kết “xem số liệu”.
   - AI không bao giờ là nguồn của con số.
5. **Tiếng Việt có dấu trên giao diện; thuật ngữ chứng khoán tiếng Anh** theo `docs/glossary.md`
   (vd “Chưa có **Plan** nào đang mở”, “Giá chạm **Stop-loss**”).
   - Thuật ngữ quốc tế dùng đúng như bảng glossary (Stop-loss, Target, P&L, Base rate, Win rate…);
     câu chữ, nút và thông báo vẫn tiếng Việt. Trong một màn không dùng lẫn hai cách gọi.

## 2. Token

Định nghĩa trong `src/api/static/app/css/tokens.css`. Mọi màu dùng `light-dark()`; component
**không** được dùng mã hex trực tiếp.

| Token | Sáng | Tối | Dùng cho |
|---|---|---|---|
| `--bg` | `#F6F5F2` | `#111318` | nền trang |
| `--surface` | `#FFFFFF` | `#191C23` | thẻ |
| `--surface-2` | `#EFEEEA` | `#22262F` | nền phụ, hover |
| `--rule` / `--rule-strong` | `#E4E2DC` / `#CFCCC4` | `#2A2E38` / `#3A3F4B` | đường phân cách **trang trí** |
| `--graphic` | `#85827A` | `#6B7180` | đồ hoạ mang thông tin, viền ô nhập (≥ 3:1) |
| `--text` / `--text-muted` | `#16181D` / `#575B66` | `#EDEEF2` / `#9EA3B0` | chữ |
| `--accent` / `--accent-soft` | `#3B4CCA` / `#ECEEFB` | `#9AA6FF` / `#23284A` | tương tác, focus |
| `--up` | `#0A7B4A` | `#4AD394` | tăng, lãi, đợt có lãi |
| `--down` | `#BE2B32` | `#FF7070` | giảm, lỗ |
| `--ref` | `#8B6200` | `#EBC152` | tham chiếu |
| `--ceil` | `#7C3CB8` | `#CD9CFF` | trần |
| `--floor` | `#04707E` | `#4BD0E3` | sàn |
| `--warn` | `#8A5A00` | `#EBB04A` | đèn vàng |

**Tương phản (WCAG 2.2 AA):**

- Mọi màu chữ ≥ 4.5:1 trên `--bg`, `--surface` và `--surface-2`, ở cả hai theme.
  - Bảng tỉ lệ đo được: `docs/refactor-plan-2026-11-15.md` §4.4.
  - Đo lại: review 15/11, §2.2.
- Thành phần đồ hoạ mang thông tin ≥ 3:1 (WCAG 1.4.11), gồm:
  - dải 10–90%;
  - ô tally “chưa đủ”;
  - chấm của chip;
  - viền ô nhập và nút lọc.
- Các thành phần này dùng `--graphic`, **không** dùng `--rule*`.
  - `--graphic` đạt ≥ 3.1:1 trên cả ba nền.
  - `--rule-strong` chỉ đạt 1.6:1.

**Màu giá Việt Nam không bao giờ đứng một mình:**

- Tăng / giảm / tham chiếu: `↑` / `↓` / `=` kèm dấu `+` / `−`.
- Trần / sàn: mũi tên kèm chữ “trần” / “sàn”.
- Mũi tên là trang trí, vì dấu `+`/`−` hoặc chữ đã mang nghĩa.
  - Khi chèn bằng CSS, ẩn khỏi trình đọc màn hình: `content: "↑ " / ""`.
- Ở theme sáng, `--up` và `--down` gần như cùng độ sáng (1.1:1). Vì vậy mọi phân biệt lãi/lỗ phải
  có thêm **hình dạng** (ô đặc / ô viền, tròn / thoi).

**Đèn kế hoạch** = hình dạng + chữ:

- Tròn = đúng kế hoạch.
- Thoi = cần xem lại.
- Vuông = kế hoạch sai.
- Viền đứt = chưa có.

**Kích thước** (Design Dials: **density 8**, motion 3, variance 7):

- Density chốt 8 ngày 15/11/2026. Số này thay cho 7 ở kế hoạch §4.1, áp dụng cho cả thẻ lẫn bảng.
- **Khoảng cách:** `--s0..--s7` = 2 · 4 · 8 · 12 · 16 · 20 · 28 · 40 px.
  - Nhịp 4 px. `--s0` dùng cho khe trong component nhỏ (tally, chip).
  - Không dùng số lẻ ngoài thang (3, 5, 6, 10 px…).
  - Bảng đệm `--s3`; thẻ đệm `--s4`/`--s5`.
- **Bo góc:** `--radius` 12, `--radius-sm` 8, pill 99.
- **Cỡ chữ:** `--fs-xs` 12 (nhỏ nhất) · 13 · **15 (thân)** · 17 · 22 · 30 · 44.
  - “Nhỏ nhất 12 px” áp dụng cả cho `<small>`, `kbd` và chữ trong SVG.
  - `<small>` lồng trong chữ 13 px phải đặt `font-size: var(--fs-xs)`, không để trình duyệt tự
    thu nhỏ.
  - Ô nhập ≥ 16 px ở ≤ 760 px để iOS không tự phóng to.
- **Chuyển động:** chỉ phản hồi trạng thái.
  - `--dur` 140 ms (vào); `--dur-exit` 100 ms (đóng dialog, toast).
  - Không có hiệu ứng hiện dần khi cuộn; không dùng GSAP.
  - Mọi chuyển động tắt khi `prefers-reduced-motion`.

## 3. Chữ

| Vai trò | Font | Ghi chú |
|---|---|---|
| Giao diện + tiêu đề | **Be Vietnam Pro** 400/500/600/700 | Thiết kế cho tiếng Việt; tự host, subset `latin` + `vietnamese` |
| Số | **JetBrains Mono** (variable) | `tabular-nums`; mọi cột số căn phải |

- Fallback dùng `size-adjust` để chữ không nhảy khi font tải xong.
- Chỉ preload một file: Be Vietnam Pro 400, subset tiếng Việt.
- Không dùng font mono cho tiêu đề (dễ vỡ dấu chồng như ặ, ỗ).

## 4. Thành phần (`src/api/static/app/js/components/`)

| Thành phần | Quy tắc |
|---|---|
| `tally` (biểu đồ đơn vị) | **Ba trạng thái:** (1) < 5 đợt: ô viền đứt `--graphic`, chữ “N đợt — chưa đủ để kết luận”, **không** tô lãi/lỗ; (2) 5–30 đợt: 1 ô = 1 đợt, ô đặc `--up` = lãi, ô viền `--down` = lỗ; (3) > 30 đợt: gộp và ghi chú “1 ô ≈ k đợt”. Có `role="img"` + `aria-label` “9 trên 14 đợt có lãi”. |
| `chip` gợi ý thống kê | **Màu trung tính** (chữ `--text-muted`, viền `--rule`, chấm `--graphic`). Chỉ khác **hình chấm** + chữ: Nghiêng mua = tròn đặc · Nghiêng tránh = vuông đặc · Trung tính = tròn rỗng · Không kết luận = viền đứt. Không dùng `--up`/`--down` cho gợi ý. |
| `chip` đèn kế hoạch | Màu trạng thái (`--up` / `--warn` / `--down`) + hình dạng ở §2 + chữ. Luôn có chữ. |
| `range` | Khoảng 10–90% kèm vạch trung vị và vạch 0. Dải và viền dùng `--graphic`. |
| KPI | Xác suất luôn kèm tần suất và mức nền (nguyên tắc 1). |
| `num-table` | Header sticky. ≤ 760 px thì xếp dọc (pattern `responsive-table`). Wrapper có `role="region"` + `tabindex="0"` + `aria-labelledby`. |
| `state-view` | Đúng 4 trạng thái: đang tải (skeleton tĩnh giữ chỗ, `role="status"`) / rỗng (câu hướng dẫn + nút) / lỗi (thông điệp tiếng Việt + mã lỗi + “Thử lại”) / sẵn sàng. |
| `modal` / `drawer` | `<dialog>` native + `showModal()` + `closedby`. **Không** tự viết focus trap / `aria-modal`. |
| `toast` | Hai vùng tách riêng: thông tin `role="status"` `aria-live="polite"`, tự tắt sau 4 s; lỗi `role="alert"`, **không tự tắt**, có nút Đóng. |
| Nút | Cao ≥ 44 px trên điện thoại, ≥ 40 px trên desktop (gồm tab, nút theme, nút pha). Có `:hover` **và** `:active`. Đang gửi: `disabled` + chữ “Đang lưu…”. Focus ring 2 px `--focus`. |
| Liên kết chữ | Vùng bấm ≥ 24 px (WCAG 2.5.8); liên kết đứng riêng (vd. “← Danh mục”, “xem số liệu”) ≥ 40 px. |

### Icon

- **Bộ duy nhất:** Phosphor, weight `regular` (MIT, `@phosphor-icons/core`).
  - Chép từng file SVG cần dùng vào `src/api/static/app/icons/` kèm `LICENSE`, giống cách làm với
    font.
  - Không thêm thư viện JS, không dùng CDN.
- **Kích thước:** 20 px trong nút / chip, 24 px ở bottom nav.
  - Màu `currentColor`; không trộn weight `fill` và `regular` ở cùng một cấp.
- **Danh sách khởi đầu:**
  - `magnifying-glass` (tìm kiếm);
  - `x` (đóng);
  - `caret-left` (quay lại);
  - cho bottom nav: `sun-horizon` (Hôm nay), `briefcase` (Danh mục), `clipboard-text` (Kế hoạch),
    `chart-line` (Thị trường), `arrows-left-right` (Phái sinh);
  - `circle-half` (giao diện).
  - Thêm icon mới thì ghi vào danh sách này.
- **Ngữ nghĩa:**
  - Icon cạnh chữ thì `aria-hidden="true"`.
  - Nút chỉ có icon thì cần `aria-label` tiếng Việt.
  - Mũi tên giá vẫn dùng ký tự chữ (§2), không dùng icon.

## 5. Biểu đồ (`src/api/static/app/js/charts/`)

- **Giá:**
  - Đường 2 px, vùng tô 7%, lưới mờ.
  - Nhãn trục bên phải làm tròn tới 500 đ.
  - Mức kế hoạch là nét đứt có nhãn trực tiếp (halo); crosshair + tooltip.
  - Không vẽ nến.
- **Phân phối tiền lệ:**
  - Dot plot / beeswarm: mỗi đợt một dấu (tròn đặc = lãi, thoi viền = lỗ), có vạch 0 và vạch
    trung vị.
  - Không dùng box plot, vì nhiều mã có < 20 đợt.
  - Trung vị lấy từ API (readmodel), **không** tự tính ở client.
  - Chú giải dùng đúng dấu thật trên biểu đồ (SVG nhỏ, không dùng ký tự ●◇).
- **Không dùng hai trục y.**
- **Heatmap:** thang phân kỳ `--down` → xám → `--up`, ô có nhãn %.
- **RRG:** palette phân loại phải chạy `dataviz/scripts/validate_palette.js` cho cả sáng và tối.
- **Truy cập:**
  - Mỗi biểu đồ có câu tóm tắt chữ (`aria-label` hoặc `figcaption`) và nút “Xem dạng bảng”.
  - Tooltip tới được bằng bàn phím: biểu đồ có `tabindex="0"`, phím ← → di chuyển, giá trị đọc qua
    một vùng `aria-live="polite"`.
  - Biểu đồ có tương tác đặt `touch-action: pan-y`.
  - Chữ trục ≥ 12 px.
- **Hiệu năng:** vẽ lại khi resize phải gộp theo `requestAnimationFrame`.

## 6. Bố cục và điều hướng

- **5 điểm đến:** Hôm nay · Danh mục · Kế hoạch · Thị trường · Phái sinh.
- **Chi tiết mã:** route `#/ma/:ticker`.
- **Điện thoại:** bottom nav 5 mục, **icon + chữ**, cao 56 px, có safe-area.
- **Desktop:** tab dạng pill trên cùng; tìm kiếm bằng `/`.
- **Mỗi màn có đúng một `<h1>`.** Có skip link tới `<main>`.
- **Đổi theme** (Tự động / Sáng / Tối):
  - phải dùng được ở mọi breakpoint;
  - trên điện thoại đặt trong nút `circle-half` ở header.
- **Thanh cố định không che focus:**
  - `html { scroll-padding-top: <cao header>; scroll-padding-bottom: 72px }` trên điện thoại.
  - Header dùng nền đặc `--bg`, không `backdrop-filter`.
- **Dải chỉ số thị trường:**
  - không cuộn ngang ẩn thanh cuộn;
  - ≤ 760 px rút còn 2 chỉ số chính.
- **Breakpoint** (giữ đúng 3 mức, không thêm):
  - ≤ 760 px: điện thoại.
  - ≤ 1180 px: hẹp.
  - còn lại: rộng. Trên màn rộng, Danh mục có thể chia đôi bảng–chi tiết.

## 7. Checklist trước khi giao (mỗi PR giao diện)

- [ ] Sáng + tối; 1440 px + 390 px, không cuộn ngang (đo `scrollWidth`); thử xoay ngang.
- [ ] Phóng chữ 200%: không vỡ layout, không mất nội dung.
- [ ] Bàn phím: tab qua mọi điều khiển, focus nhìn thấy và **không bị header/bottom nav che**, Esc
      đóng dialog, tooltip biểu đồ tới được bằng phím.
- [ ] `prefers-reduced-motion`: không còn chuyển động.
- [ ] Mọi chuỗi từ API vào DOM đi qua `html`` ` hoặc `textContent` (không `innerHTML` thô).
- [ ] Tương phản ≥ 4.5:1 với chữ, ≥ 3:1 với thành phần đồ hoạ (đo bằng script, cả hai theme).
- [ ] Chữ nhỏ nhất 12 px (kể cả `<small>`, `kbd`, SVG); vùng bấm ≥ 24 px, nút ≥ 40/44 px.
- [ ] Trạng thái đang tải / rỗng / lỗi đều có, thông điệp tiếng Việt.
- [ ] Icon chỉ từ bộ Phosphor đã chép vào `app/icons/`.
- [ ] Class sinh động đã thêm vào `purgecss_safelist.json`; đã tăng `?v=`.
