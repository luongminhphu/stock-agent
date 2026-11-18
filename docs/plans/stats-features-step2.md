# Bước 2 — Tính năng thống kê (thay verdict /pretrade bằng thẻ Base rate)

Nền: engine `src/stats/` của bước 1 (PR #182). Nguyên tắc output giữ nguyên: tóm tắt ≤2 câu tiếng
Việt đời thường → số liệu chi tiết; luôn n, giai đoạn, P10/P50/P90, baseline, cảnh báo n<30, tần suất
trước tỷ lệ; validator `stats.language` chạy trên mọi câu tóm tắt **và** mọi văn bản AI.

## Chia PR (mỗi PR ≤ 2 segment, merge khi CI xanh)

| PR | Segment | Nội dung |
|---|---|---|
| 2A | stats | Phân tích thuần: drawdown, volregime, liquidity, seasonality (BH), breadth, valuation percentile, event study, portfolio (tương quan, tập trung ngành, bootstrap Monte Carlo, replay khủng hoảng), decision log (win rate, expectancy, giữ lỗ vs giữ lãi, so với DCA), extremes (percentile cực đoan cho briefing), invalidation định lượng (model điều kiện + đánh giá) |
| 2B | market (+ bot chỉ đăng ký giờ ở PR riêng) | `market/stats_service.py`: nạp dữ liệu (lịch sử dài tới 2008 cho replay, VN-Index, rổ mã theo ngành, fundamentals PIT, sự kiện DN), cache; job đồng bộ sự kiện DN `market/jobs.py` + `@guarded` |
| 2C | api + readmodel | `/api/v2/stats/*`: baserate, drawdown, valuation, volregime, liquidity, event, seasonality, breadth, portfolio, decisions — DTO 2 lớp (`summary`, `detail`) |
| 2D | bot | Lệnh Discord /baserate /drawdown /valuation /volregime /liquidity /event /seasonality /breadth; embed tóm tắt trước, số liệu sau |
| 2E | thesis + ai | /pretrade: bỏ verdict BULLISH/BEARISH, trả **thẻ Base rate** + kiểm tra rủi ro định lượng; AI chỉ diễn giải số, output qua validator; thesis invalidation phải là điều kiện định lượng (`stats.conditions`) |
| 2F | briefing + ai | Briefing chỉ nêu chỉ số ở percentile cực đoan (≤P5/≥P95) kèm n, giai đoạn |
| 2G | portfolio + readmodel | Decision log: win rate, expectancy, giữ lỗ vs giữ lãi, so với DCA VN-Index / E1VFVN30 |

## Khoảng trống dữ liệu (xử lý: báo "chưa có dữ liệu", không bịa)

- Room ngoại, danh sách cắt margin, lịch review rổ chỉ số: chưa có nguồn → `liquidity`/`event` trả
  phần còn thiếu là `unavailable` kèm lý do; thêm sau khi có nguồn.
- P/B lịch sử: kiểm endpoint VCI; chưa có thì `valuation` chỉ P/E.
- Ngày công bố KQKD: vẫn ước tính cuối quý + 45 ngày, ghi rõ trong output.
- Mã đã hủy niêm yết: cảnh báo survivorship (quyết định bước 1).

## Test bắt buộc

Look-ahead cho mọi phân tích theo thời gian; lời giải tính tay cho drawdown/hồi phục, BH, bootstrap
(seed cố định), DCA; validator ngôn ngữ trên mọi tóm tắt và output AI (kể cả khi AI trả câu dự báo →
bị chặn/viết lại); golden Base rate cũ chỉ đổi khi có quyết định riêng.
