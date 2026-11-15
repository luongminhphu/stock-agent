# stock-agent — Design System MASTER

> **Nguồn sự thật cho mọi quyết định giao diện.** Trang trong `pages/<màn>.md` (nếu có)
> được ưu tiên hơn file này cho riêng màn đó.
> Hướng đã chọn: **C · Bằng chứng trước** (duyệt 15/11/2026).
> Bản mẫu tham chiếu: `docs/design/redesign/c-bang-chung/`.
>
> Ghi chú nguồn: skill `ui-ux-pro-max` trong môi trường này không có `scripts/search.py`, nên
> file này **viết tay** theo bảng 10 nhóm quy tắc trong SKILL.md. Tham số Design Dials do tôi
> chọn, không phải kết quả tra cứu. Khi có `search.py`, chạy lại truy vấn
> `"fintech stock portfolio decision dashboard data-dense" --design-system --density 8 --motion 3 --variance 7`
> để đối chiếu, **không ghi đè** file này nếu chưa được duyệt.

## 1. Nguyên tắc sản phẩm

1. **Bằng chứng trước, kết luận sau.**
   - Luôn hiện số đợt tiền lệ dưới dạng tần suất tự nhiên (“9/14 đợt có lãi”) trước, rồi mới đến
     %.
   - Không bao giờ hiện xác suất mà thiếu số đợt và mức nền của chính mã.
2. **Thể hiện sự không chắc chắn.**
   - Dùng khoảng 10%–90% kèm trung vị, không dùng một con số đơn lẻ.
   - Gắn nhãn độ tin cậy: cao (≥ 20 đợt) / vừa (10–19) / thấp (5–9) / không đủ (< 5).
3. **Bình tĩnh.**
   - Không nhấp nháy khi giá đổi, không đếm ngược, không huy hiệu hay gamification, không dùng
     màu kêu gọi hành động cho “mua”.
   - Hiện giờ của số liệu (“số liệu lúc 14:05”).
4. **AI chỉ diễn giải.**
   - Mọi đoạn AI có nhãn “AI diễn giải” kèm liên kết “xem số liệu”.
   - AI không bao giờ là nguồn của con số.
5. **Tiếng Việt có dấu trên giao diện.**
   - Giữ thuật ngữ quốc tế khi người dùng quen: Stop-loss, Target, P&L.
   - Không pha nhãn tiếng Anh vào bảng (Win rate → Xác suất lãi, Edge → Chênh so với nền).

## 2. Token

Định nghĩa trong `src/api/static/app/css/tokens.css`. Mọi màu dùng `light-dark()`; component
**không** được dùng mã hex trực tiếp.

| Token | Sáng | Tối | Dùng cho |
|---|---|---|---|
| `--bg` | `#F6F5F2` | `#111318` | nền trang |
| `--surface` | `#FFFFFF` | `#191C23` | thẻ |
| `--surface-2` | `#EFEEEA` | `#22262F` | nền phụ, hover |
| `--rule` / `--rule-strong` | `#E4E2DC` / `#CFCCC4` | `#2A2E38` / `#3A3F4B` | đường kẻ, viền |
| `--text` / `--text-muted` | `#16181D` / `#575B66` | `#EDEEF2` / `#9EA3B0` | chữ |
| `--accent` / `--accent-soft` | `#3B4CCA` / `#ECEEFB` | `#9AA6FF` / `#23284A` | tương tác, focus |
| `--up` | `#0A7B4A` | `#4AD394` | tăng, lãi, đợt có lãi |
| `--down` | `#BE2B32` | `#FF7070` | giảm, lỗ |
| `--ref` | `#8B6200` | `#EBC152` | tham chiếu |
| `--ceil` | `#7C3CB8` | `#CD9CFF` | trần |
| `--floor` | `#04707E` | `#4BD0E3` | sàn |
| `--warn` | `#8A5A00` | `#EBB04A` | đèn vàng |

**Tương phản (WCAG 2.2 AA):**

- Mọi màu chữ ≥ 4.5:1 trên `--bg` và `--surface`, ở cả hai theme.
- Bảng tỉ lệ đo được: `docs/refactor-plan-2026-11-15.md` §4.4.

**Màu giá Việt Nam không bao giờ đứng một mình:**

- Tăng / giảm / tham chiếu: `↑` / `↓` / `=` kèm dấu `+` / `−`.
- Trần / sàn: mũi tên kèm chữ “trần” / “sàn”.

**Đèn kế hoạch** = hình dạng + chữ:

- Tròn = đúng kế hoạch.
- Thoi = cần xem lại.
- Vuông = kế hoạch sai.
- Viền đứt = chưa có.

**Kích thước** (Design Dials: density 8, motion 3, variance 7):

- Khoảng cách: `--s1..--s7` = 4 · 8 · 12 · 16 · 20 · 28 · 40 px.
- Bo góc: `--radius` 12, `--radius-sm` 8, pill 99.
- Cỡ chữ: `--fs-xs` 12 (nhỏ nhất) · 13 · **15 (thân)** · 17 · 22 · 30 · 44.
- Chuyển động: chỉ phản hồi trạng thái, 120–160 ms. Mọi chuyển động tắt khi
  `prefers-reduced-motion`.

## 3. Chữ

| Vai trò | Font | Ghi chú |
|---|---|---|
| Giao diện + tiêu đề | **Be Vietnam Pro** 400/500/600/700 | Thiết kế cho tiếng Việt; tự host, subset `latin` + `vietnamese` |
| Số | **JetBrains Mono** (variable) | `tabular-nums`; mọi cột số căn phải |

- Fallback dùng `size-adjust` để chữ không nhảy khi font tải xong.
- Chỉ preload một file: Be Vietnam Pro 400, subset tiếng Việt.

## 4. Thành phần (`src/api/static/app/js/components/`)

| Thành phần | Quy tắc |
|---|---|
| `tally` (biểu đồ đơn vị) | 1 ô = 1 đợt. Ô đặc `--up` = lãi, ô viền `--down` = lỗ. Hơn 30 đợt thì gộp và ghi chú. Có `role="img"` + `aria-label` “9 trên 14 đợt có lãi”. |
| `chip` | Gợi ý thống kê và đèn kế hoạch. Luôn có chữ; hình chấm theo trạng thái. |
| `range` | Khoảng 10–90% kèm vạch trung vị và vạch 0. |
| `num-table` | Header sticky. ≤ 760 px thì xếp dọc (pattern `responsive-table`). Wrapper có `role="region"` + `tabindex="0"` + `aria-labelledby`. |
| `state-view` | Đúng 4 trạng thái: đang tải (skeleton giữ chỗ) / rỗng (câu hướng dẫn + nút) / lỗi (thông điệp tiếng Việt + mã lỗi + “Thử lại”) / sẵn sàng. |
| `modal` / `drawer` | `<dialog>` native + `showModal()` + `closedby`. **Không** tự viết focus trap / `aria-modal`. |
| `toast` | Vùng `role="status"` `aria-live="polite"`; lỗi dùng `role="alert"`. |
| Nút | Cao ≥ 44 px trên điện thoại, ≥ 40 px trên desktop. Focus ring 2 px `--focus`. |

## 5. Biểu đồ (`src/api/static/app/js/charts/`)

- **Giá:** đường 2 px, vùng tô 7%, lưới mờ, nhãn trục bên phải làm tròn tới 500 đ, mức kế hoạch
  là nét đứt có nhãn trực tiếp (halo), crosshair + tooltip.
- **Phân phối tiền lệ:** mỗi đợt một dấu (tròn đặc = lãi, thoi viền = lỗ), có vạch 0 và vạch
  trung vị.
- **Không dùng hai trục y.**
- **Heatmap:** thang phân kỳ `--down` → xám → `--up`.
- **RRG:** palette phân loại phải chạy `dataviz/scripts/validate_palette.js` cho cả sáng và tối.
- Mỗi biểu đồ có chế độ xem bảng thay thế.

## 6. Bố cục và điều hướng

- **5 điểm đến:** Hôm nay · Danh mục · Kế hoạch · Thị trường · Phái sinh.
- **Chi tiết mã:** route `#/ma/:ticker`.
- **Điện thoại:** bottom nav 5 mục (cao 56 px, có safe-area).
- **Desktop:** tab dạng pill trên cùng; tìm kiếm bằng `/`.
- **Breakpoint** (giữ đúng 3 mức, không thêm):
  - ≤ 760 px: điện thoại.
  - ≤ 1180 px: hẹp.
  - còn lại: rộng. Trên màn rộng, Danh mục có thể chia đôi bảng–chi tiết.

## 7. Checklist trước khi giao (mỗi PR giao diện)

- [ ] Sáng + tối; 1440 px + 390 px, không cuộn ngang (đo `scrollWidth`).
- [ ] Bàn phím: tab qua mọi điều khiển, focus nhìn thấy, Esc đóng dialog.
- [ ] `prefers-reduced-motion`: không còn chuyển động.
- [ ] Mọi chuỗi từ API vào DOM đi qua `html`` ` hoặc `textContent` (không `innerHTML` thô).
- [ ] Tương phản ≥ 4.5:1 với chữ, ≥ 3:1 với thành phần đồ hoạ.
- [ ] Trạng thái đang tải / rỗng / lỗi đều có, thông điệp tiếng Việt.
- [ ] Class sinh động đã thêm vào `purgecss_safelist.json`; đã tăng `?v=`.
