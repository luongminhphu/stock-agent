# Thiết kế ngắn: quy trình merge tối giản + chuyển tab nhanh

Ngày: 10/12/2026 · Trạng thái: chờ chủ dự án duyệt.

## 1. Quy trình merge tối giản giống Infra-Cap-Ops (chủ dự án chọn cách A)

**Vì sao:** Đợt "Câu chuyện tiền lệ" phải chia thành 4 PR xếp chồng, mỗi PR chờ khoảng 10 phút CI rồi mới merge lần lượt.
Như vậy là quá nặng. Infra-Cap-Ops chỉ có 1 workflow, chạy khi đã vào `main`, không chặn PR; mỗi việc là một PR.

**Làm:**
- Xoá `.github/workflows/pr-check.yml`, tức bỏ luật tối đa 2 segment mỗi PR.
- `ci.yml`:
  - Bỏ trigger `pull_request`. Chỉ chạy khi push lên `main` và khi chạy tay (`workflow_dispatch`), để báo sau khi merge chứ không chặn merge.
  - Giữ nguyên các job, vì chúng chỉ còn là báo cáo.
- `CLAUDE.md`, `README.md`, các skill `.claude/skills/stock-backend` và `stock-ui`, `.github/PULL_REQUEST_TEMPLATE.md`:
  - Xoá luật "mỗi PR chạm tối đa 2 segment" và "PR backend không trộn PR giao diện".
  - Thêm luật kiểu ICO: **mỗi việc một PR; trước khi tạo PR chạy `pytest` (gồm characterization), `ruff check`, `lint-imports`, và `node --test` nếu chạm giao diện.**
- Giữ nguyên: import-linter contract (chạy cục bộ), characterization golden, luật bảo mật.

**Không làm:** build/push image như ICO (stock-agent chưa có registry; thêm khi có nhu cầu deploy). Không đổi branch protection trên GitHub (nếu đang bật required checks, chủ dự án tắt trong Settings).

**Đánh đổi đã chấp nhận:** lỗi tính toán chỉ bị bắt khi người làm chạy test trước PR; CI trên `main` báo muộn sau merge.

## 2. Chuyển tab nhanh (chủ dự án chọn A + B)

**Vì sao:** Chuyển qua lại giữa các tab, trang bị tải chậm. Có hai nguyên nhân trong code:
1. Mỗi lần mở màn, `/api/v2/screens/*` tính lại từ đầu và không có cache. Màn Danh mục lấy giá mọi mã, tính base rate từng mã, rồi dựng câu chuyện (ngân sách tối đa 6 giây).
2. Trình duyệt dựng store mới mỗi lần mở tab (`createStore` → `state.data = null`), nên luôn hiện "đang tải" rồi chờ lại.

**A. Nhớ dữ liệu ở trình duyệt (stale-while-revalidate):**
- Trong `js/core/`, cache trong bộ nhớ theo URL cho các GET `/api/v2/screens/*` (một `Map`, sống trong phiên tab, không dùng localStorage).
- Mở lại một màn đã xem thì hiện ngay dữ liệu cũ, đồng thời gọi lại API ngầm; có dữ liệu mới thì vẽ lại.
- Hiện "số liệu lúc HH:MM" như hiện có, không thêm hiệu ứng nhấp nháy.
- Bất kỳ request ghi (POST / PUT / PATCH / DELETE) nào thành công thì xoá toàn bộ cache này, để sau khi giao dịch hay sửa watchlist không bao giờ hiện số cũ.

**B. Cache ở máy chủ:**
- Các màn `board`, `ticker/{t}`, `market`, `derivatives`, `today`, `plans` dùng `DashboardTTLCache` sẵn có.
- Namespace riêng cho từng màn, khoá theo user (+ ticker).
- TTL 60 giây; riêng `derivatives` 30 giây, vì giá HĐ đổi nhanh trong phiên.
- Chỉ cache kết quả **đầy đủ** (`partial` rỗng); kết quả thiếu panel thì lần sau tính lại.
- Thêm các namespace màn vào nhóm bị xoá khi có thay đổi (`invalidate_after_commit`: giao dịch, quyết định, watchlist, kế hoạch).

**Không làm:** service worker hay cache bền giữa các lần mở trình duyệt; tính trước câu chuyện bằng job nền; tối ưu riêng lần tải mã lạ đầu tiên.

**Rủi ro đã biết:**
- Cache máy chủ là theo từng process. `uvicorn --workers 2` nên mỗi worker có cache riêng (S-16), và bot ghi dữ liệu thì không xoá được cache của API. TTL ngắn 30–60 giây giới hạn thời gian thấy số cũ.

**Mục tiêu đo được:**
- Quay lại một tab đã mở: dữ liệu hiện ra < 100 ms (trước đây chờ lại toàn bộ API).
- Mở màn lần hai trong vòng 60 giây: API trả < 50 ms nhờ cache máy chủ.

## Để lại cho builder
- Chi tiết tên hàm và tệp, test cho cache JS và cache màn, cách hiển thị khi đang làm mới ngầm (giữ nội dung, không skeleton).
