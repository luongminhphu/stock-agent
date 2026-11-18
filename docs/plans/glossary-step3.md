# Bước 3 — Thân thiện người mới (`src/glossary/`)

Yêu cầu chủ dự án (18/11/2026): glossary có term, alias, định nghĩa 1 câu, ví dụ đời thường, vì sao
quan trọng, cấp độ (cơ bản / chuyên sâu). Định nghĩa viết tay; AI chỉ bổ sung term còn thiếu, gắn
nhãn "AI giải thích" và chờ duyệt. Web: tooltip cho mọi thuật ngữ (hover/chạm, bàn phím), subtitle
"Con số này nghĩa là gì?" dưới mỗi chart/thẻ, toggle Cơ bản/Chuyên sâu (mặc định Cơ bản). Discord:
embed có tóm tắt đầu tiên, footer liệt kê thuật ngữ, nút "📖 Giải thích" (ephemeral), /hoi <thuật
ngữ>, /settings level.

## Chia PR (≤ 2 segment mỗi PR)

| PR | Segment | Nội dung |
|---|---|---|
| 3A | glossary + api | Segment mới `src/glossary/`: dữ liệu viết tay (`terms_vi.yaml`/py), model Term, service tra cứu (alias, không dấu), phát hiện thuật ngữ trong văn bản; bảng đề xuất AI (`glossary_suggestions`, migration, trạng thái pending/approved/rejected); contract import-linter `glossary-pure-data`; API `/api/v2/glossary` (list, get, find-in-text), `/api/v2/glossary/suggestions` (list, approve, reject); `/api/v2/settings/level` (cơ bản/chuyên sâu, lưu theo owner) |
| 3B | ai (+ glossary nếu cần) | Agent AI đề xuất định nghĩa cho term thiếu (output qua validator ngôn ngữ, lưu pending, nhãn "AI giải thích"); agent "Con số này nghĩa là gì?" diễn giải 1–2 câu từ số liệu đã tính (cache theo explain/cache_ttl) |
| 3C | api static | Tooltip (`<button>` + popover, hover/chạm/Enter/Esc, aria-describedby) cho mọi thuật ngữ có trong glossary; subtitle "Con số này nghĩa là gì?" dưới mỗi chart/thẻ (mở rộng tại chỗ); toggle Cơ bản/Chuyên sâu ở header (mặc định Cơ bản; Cơ bản ẩn P10/P90, chi tiết kỹ thuật); trang duyệt đề xuất AI |
| 3D | bot | Footer liệt kê thuật ngữ có trong embed; nút "📖 Giải thích" (ephemeral, chỉ chủ dự án); `/hoi <thuật ngữ>` (autocomplete); `/settings level` |

## Test bắt buộc

Coverage glossary: mọi thuật ngữ trong `docs/glossary.md` và mọi nhãn đang hiển thị (FEATURE_LABELS,
REASON, nhãn thẻ) có định nghĩa; định nghĩa qua validator ngôn ngữ, ≤1 câu; đề xuất AI không tự
thành "đã duyệt"; tooltip bàn phím; Discord ephemeral + limits.

## Lưu ý về "viết tay"

Bộ định nghĩa khởi tạo do Claude soạn trong repo (nguồn `seed`), không phải do AI sinh lúc chạy;
chủ dự án duyệt/sửa trực tiếp trong file. Đề xuất AI lúc chạy luôn có nhãn "AI giải thích".
