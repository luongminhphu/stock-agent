# stats

Owner: thống kê tiền lệ thuần tính toán (bước 1 của `docs/plans/stats-engine-step1.md`).

**Boundary:** nhận dữ liệu đã nạp (giá, sự kiện doanh nghiệp, fundamentals) làm tham số, trả về
kết quả thống kê. **Không I/O** (không DB, không HTTP, không log), không import segment nào khác
trong `src/` — contract `stats-pure` trong `.importlinter`. Chỉ dùng numpy, pandas, scipy,
pydantic và thư viện chuẩn. Phần nạp dữ liệu nằm ở `market` (`market/stats_inputs.py`).

**Không dự báo:** kết quả là thống kê lịch sử. Văn bản cho người dùng đi qua
`language.check_plain_language` (cấm "sẽ tăng/giảm", "nên mua/bán" và biến thể).

| Module | Vai trò |
|---|---|
| `frame.py` | `PriceFrame`: OHLCV ngày của một mã (index = phiên), `source`, `adjusted`, `delisted_on` |
| `adjust.py` | `CorporateAction`; `adjust_prices` (điều chỉnh lùi theo ngày GDKHQ); `cross_check` (kiểm chuỗi giá đã điều chỉnh của nguồn, trả `DataWarning`) |
| `pit.py` | `PitFundamentals.as_of(d)`: chỉ số liệu có `published_on <= d` |
| `conditions.py` | `Condition` = discriminated union Pydantic (`price_vs_ma`, `return_over`, `drawdown_from_high`, `volume_ratio`, `rsi_band`, `valuation_percentile`, `market_regime`, `and`, `or`, `not`); tính véc-tơ, giá trị ngày t chỉ dùng dữ liệu ≤ t |
| `episodes.py` | Lợi nhuận Close(t) → Close(t+h), chọn đợt không chồng lấn, baseline mọi ngày |
| `returns.py` | `conditional_returns(target, condition, *, frames, horizons, fundamentals, market)` |
| `report.py` | `ConditionalReturns`, `HorizonStats`; `plain_summary()` ≤ 2 câu, `detail_lines()`, `warnings()` |
| `language.py` | Bộ lọc câu chữ dùng chung (bước 2 dùng lại cho văn bản AI) |

Phân tích bước 2 (`docs/plans/stats-features-step2.md`, PR 2A). Mỗi hàm trả một model Pydantic có
`plain_summary()` (≤ 2 câu, qua `common.summary` → `check_plain_language`), `detail_lines()`,
`warnings()`; phần thiếu dữ liệu là `common.Unavailable` kèm lý do. Hàm theo thời gian nhận
`as_of` và chỉ đọc dữ liệu ≤ `as_of`.

| Module | Hàm chính |
|---|---|
| `common.py` | `Unavailable`, `Period`, `Quantiles`, `percentile_rank`, `summary`, `horizon_stats` |
| `drawdown.py` | `analyze_drawdown`: drawdown hiện tại, percentile, đợt đỉnh → đáy → về lại đỉnh |
| `volregime.py` | `analyze_vol_regime`: biến động 20 phiên năm hoá, mức thấp/bình thường/cao, lợi nhuận sau mỗi mức |
| `liquidity.py` | `analyze_liquidity`: ADTV 20/60, số phiên để thoát vị thế, phiên trần/sàn, room ngoại |
| `seasonality.py` | `analyze_seasonality`: tháng/thứ, t-test một mẫu + Benjamini–Hochberg |
| `breadth.py` | `analyze_breadth`: % mã trên MA50/MA200, tăng/giảm, đỉnh/đáy 52 tuần |
| `valuation.py` | `analyze_valuation`: percentile P/E, P/B 10 năm (PIT) và so với mã cùng ngành |
| `events.py` | `event_study`: lợi nhuận sau sự kiện, so với thị trường (market-adjusted) |
| `portfolio.py` | `correlation_matrix`, `sector_concentration`, `bootstrap_portfolio`, `crisis_replay` (`CRISIS_WINDOWS`) |
| `decisions.py` | `analyze_decisions`: win rate, expectancy, giữ lỗ vs giữ lãi, cùng dòng tiền vào chỉ số |
| `extremes.py` | `find_extremes`: chỉ số có giá trị mới nhất ≤ P5 hoặc ≥ P95 lịch sử của chính nó |
| `momentum.py` | `analyze_momentum`: percentile lợi nhuận 20 phiên (tăng nóng ≥ P90); `chase_outcomes`: kết quả các lệnh mua đuổi |
| `stories.py` | `build_stories`: chọn tối đa 3 điều đáng chú ý theo `PRIORITY` (thói quen mua đuổi, vị thế đang lỗ, tăng nóng, giảm sâu, basis, khó thoát, rẻ/đắt, dao động mạnh) và kể bằng một câu ≤ 120 ký tự kèm bằng chứng (số lần tiền lệ, số lần giá cao hơn sau khoảng 3 tháng, lần gần nhất, mức giảm thêm xấu nhất); không gì nổi bật → `calm`, chưa có lịch sử → `no_history` |
| `invalidation.py` | `InvalidationRule` (Condition + nhãn), `evaluate` |

## Quy ước tính

- Horizon tính bằng **phiên giao dịch** (5, 20, 60, 250). "Giá cao hơn" = lợi nhuận > 0.
- Đợt độc lập: chọn tham lam từ ngày sớm nhất; đợt kế tiếp bắt đầu sớm nhất ở t + h.
- Baseline: mọi ngày cùng mã/rổ, trong cùng giai đoạn điều kiện đã xác định được (cửa sổ chồng
  lấn, `n` là số ngày).
- Phân vị: `numpy.percentile(..., method="linear")` (Hyndman & Fan type 7).
- `small_sample` khi số đợt < 30. Kết quả theo rổ luôn có `survivorship_bias=True` (chưa nạp mã
  đã hủy niêm yết; quyết định chủ dự án 18/11/2026).
