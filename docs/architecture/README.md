# Kiến trúc — mục lục

Tài liệu kiến trúc của stock-agent (modular monolith). Cập nhật 16/11/2026.

| Tài liệu | Nội dung |
|---|---|
| [`events.md`](events.md) | Event bus và outbox: cơ chế, bảng ai phát / ai nghe, thời điểm phát so với commit, sơ đồ, việc còn lại. **Cập nhật trong cùng PR khi thêm event hoặc outbox kind.** |
| [`adr-0001-shared-quote-store.md`](adr-0001-shared-quote-store.md) | ADR 0001 (S-21): API và bot dùng chung bảng giá đã lưu thay vì bộ giới hạn tốc độ dùng chung. Mặc định tắt (`QUOTE_SHARED_MAX_AGE_SECS=0`). |

## Ở chỗ khác

- Ranh giới segment và contract import: `CLAUDE.md`, `.importlinter` (10 contract, đều chặn
  merge), README của từng segment `src/<segment>/README.md`.
- Skill dự án: `.claude/skills/stock-backend/SKILL.md` (backend), `.claude/skills/stock-ui/SKILL.md`
  (giao diện `/app`).
- Kiến trúc đích, lộ trình và trạng thái: `docs/refactor-plan-2026-11-15.md` (§3 kiến trúc đích,
  §5 lộ trình, các mục "Trạng thái" ở cuối).
- Báo cáo rà soát gốc (15/11/2026): `docs/audit/2026-11-15/` (`adapters.md`,
  `scheduler-events.md`, `schema-query.md`, `security.md`, `frontend.md`).
- Thiết kế giao diện: `design-system/stock-agent/MASTER.md`.
- Lịch job: docstring của `src/bot/scheduler.py` (mọi `JobSpec`, giờ ICT) và
  `src/market/snapshot_scheduler.py` (`thesis.snapshot`).

## Thêm ADR

Đặt tên `adr-NNNN-<slug>.md`, gồm: trạng thái, ngày, mục kế hoạch liên quan, bối cảnh, các phương
án (ưu/nhược), quyết định, hệ quả. Thêm một dòng vào bảng trên.
