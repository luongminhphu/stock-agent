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

## Quy ước tính

- Horizon tính bằng **phiên giao dịch** (5, 20, 60, 250). "Giá cao hơn" = lợi nhuận > 0.
- Đợt độc lập: chọn tham lam từ ngày sớm nhất; đợt kế tiếp bắt đầu sớm nhất ở t + h.
- Baseline: mọi ngày cùng mã/rổ, trong cùng giai đoạn điều kiện đã xác định được (cửa sổ chồng
  lấn, `n` là số ngày).
- Phân vị: `numpy.percentile(..., method="linear")` (Hyndman & Fan type 7).
- `small_sample` khi số đợt < 30. Kết quả theo rổ luôn có `survivorship_bias=True` (chưa nạp mã
  đã hủy niêm yết; quyết định chủ dự án 18/11/2026).
