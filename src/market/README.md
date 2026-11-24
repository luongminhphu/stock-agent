# market

Owner: market data.

**Boundary:** symbol registry (HOSE/HNX/UPCoM), quote service, OHLCV history, technical/context/news service, market data adapters.

**Contract:** Exposes `QuoteService`, `OHLCVService`, and `SymbolRegistry` as the public API. Adapters are internal implementation details.

**Do NOT put here:** thesis logic, watchlist state, AI prompts.

`market` dùng `src/stats` (thuần tính toán); `stats` không bao giờ import `market` (contract
`stats-pure`).

`market` is upstream (contract `market-upstream`): it imports no readmodel, thesis, portfolio,
briefing or watchlist. Callers pass ticker universes and jobs in.

## Thành phần khác

| Module | Vai trò |
|---|---|
| `baserate.py`, `baserate_actions.py` | Thống kê tiền lệ theo chính mã (khoá bằng characterization test); cache báo cáo LRU 500 mục (D-30) |
| `candle_store.py` | Nến ngày lưu DB; xoá + upsert + cập nhật coverage trong **một** transaction (D-24) |
| `ohlcv_service.py` | Nến theo yêu cầu, `_CandleCache` LRU (D-30) |
| `rrg_service.py` | `RRGService.compute` cho biểu đồ xoay vòng |
| `derivatives.py`, `deriv_sim.py` | HĐTL VN30: hợp đồng, basis, ký quỹ, giả lập |
| `trading_calendar.py` | `VNTradingCalendar` (được inject vào `platform.scheduling`) |
| `jobs.py` | Job `market.eod_close_capture` (14:50 + 15:05 ICT); bot chỉ đăng ký giờ và truyền danh sách mã. Job `market.corporate_actions_sync` (`CorporateActionSyncJob`, `@guarded`, dự kiến 17:30 ICT ngày giao dịch, chạy bù tới 21:00): đồng bộ sự kiện DN từ VCI cho mã đã biết (danh mục, watchlist, kế hoạch), chèn nếu chưa có; mã mới đọc từ 2000, mã đã có đọc 400 ngày gần nhất. Chưa đăng ký trong `bot/scheduler.py` (PR bot riêng); `platform.bootstrap.build_corporate_action_sync_job` dựng sẵn |
| `snapshot_scheduler.py` | Vỏ `tasks.loop` cho job `thesis.snapshot` (15:10 ICT, JobSpec ở đây, logic ở `thesis/snapshot_job.py`, inject từ `platform.bootstrap`) |
| `corporate_actions.py` | Bảng `market_corporate_actions` (ngày GDKHQ, loại, tỷ lệ/tiền): `CorporateActionRepository` (đọc, chèn nếu chưa có — dòng nhập tay không bị nguồn ghi đè), `sync_from_vci` (caller commit) |
| `adapters/vci_corporate_actions.py` | Sự kiện doanh nghiệp từ VCI IQ `v1/events` (DIV, ISS) → `stats.CorporateAction`; quyền mua không có giá phát hành, ESOP/phát hành riêng lẻ bị bỏ qua |
| `stats_service.py` | `StatsService`: điểm vào duy nhất cho thống kê (`bootstrap.get_stats_service()`). Nạp nến (OHLCVService), VN-Index, fundamentals PIT, mã cùng ngành (registry, tối đa 8), sự kiện DN; gọi `src/stats` trong `asyncio.to_thread`; cache TTL 15 phút + LRU theo (phương thức, tham số, ngày `as_of`). Thiếu dữ liệu → `Unavailable` (không cache). `momentum` / `chases`: đà tăng nóng và kết quả các lần mua đuổi (`src/stats/momentum.py`). Rổ breadth mặc định `VN30_SEED` (khối VN30 của seed registry, Q1/2026) |
| `stats_inputs.py` | Nạp dữ liệu cho `src/stats`: nến đã lưu → `PriceFrame` (một query cho cả rổ), `check_price_adjustment` (kiểm chéo giá VCI với bảng sự kiện), fundamentals → PIT |

## Giá dùng cho tính toán (Q5 / D-19)

`Quote.settled_price` = `close` nếu phiên đã chốt, ngược lại `price`. Mọi panel, P&L và outcome
dùng đúng quy tắc này.

## Bảng giá dùng chung giữa API và bot (S-21)

`QuoteService(shared_max_age_secs=…)` từ `QUOTE_SHARED_MAX_AGE_SECS`. **Mặc định 0 = tắt.** Khi
> 0, trong giờ giao dịch, mã có dòng `market_quote_cache` lưu trong N giây được lấy từ DB; chỉ mã
thiếu/cũ mới gọi CTCK. Lý do và lựa chọn: `docs/architecture/adr-0001-shared-quote-store.md`.
Giới hạn tốc độ (`adapters/http_guard.py`) vẫn tính theo từng process.

## Nguồn dữ liệu

| Vai trò | Adapter | Endpoint | Ghi chú |
|---|---|---|---|
| Bảng giá — chính | `VCIAdapter` | trading.vietcap.com.vn `price/symbols/getList` | realtime, VND |
| Bảng giá — dự phòng 1 + nguồn đối chứng | `KBSAdapter` | kbbuddywts.kbsec.com.vn `stock/iss` | realtime, VND |
| Bảng giá — dự phòng 2 | `VNDirectAdapter` | finfo-api.vndirect.com.vn `v4/stock_prices` | theo ngày, API trả nghìn đồng → ×1000 |
| Nến ngày (OHLCV) | `VCIOHLCVAdapter` | trading.vietcap.com.vn `chart/OHLCChart/gap-chart` | ngày nến tính theo giờ ICT |

`ChainedAdapter` thử lần lượt VCI → KBS → VNDirect; mã nào nguồn trước không trả về
thì lấy từ nguồn sau. Mỗi mã chỉ lấy dữ liệu từ một nguồn (không trộn trường).

## Đồng nhất giá mở/đóng cửa với CTCK

- `price_rules`: bước giá theo sàn (HOSE 10/50/100đ, HNX/UPCoM 100đ) và giờ chốt giá đóng
  cửa (HOSE/HNX 14:45 sau ATC, UPCoM 15:00 vì không có ATC).
- `price_reconciliation.SessionPriceReconciler`: khi chốt phiên, mỗi mã lấy open/close theo
  thứ tự ưu tiên (1) nến ngày chính thức của đúng phiên, (2) đồng thuận bảng giá VCI–KBS,
  (3) nguồn chính; sau đó làm tròn về bước giá và kiểm tra biên trần/sàn. Bất thường được log
  `price_reconcile.flagged` (lệch nến / lệch nguồn đối chứng / lệch bước giá / ngoài biên).
- `QuoteService.capture_eod_close(now=..., reconciler=...)` chỉ chốt mã có sàn đã đóng giá;
  mã còn lại trả về `pending`. Bot chạy lúc 14:50 (HOSE/HNX) và 15:05 ICT (UPCoM + phần còn lại).
