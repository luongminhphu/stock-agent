# Bước 1 — Data & engine thống kê (`src/stats/`)

Định hướng (chủ dự án, 18/11/2026): app cho nhà đầu tư cá nhân không chuyên; không dự đoán, không
tín hiệu mua/bán; mọi output là thống kê lịch sử, diễn đạt dễ hiểu (tóm tắt ≤2 câu + số liệu chi
tiết, luôn có n, giai đoạn dữ liệu, P10/P50/P90, baseline, cảnh báo khi n<30, ưu tiên tần suất).

## Hiện trạng (đã khảo sát)

| Hạng mục | Hiện có | Khoảng trống |
|---|---|---|
| OHLCV ngày | `market_daily_candles` (VCI, giá **đã điều chỉnh theo nguồn**), tự phát hiện nguồn điều chỉnh lại và tải lại toàn bộ lịch sử (`candle_store.py`) | Không có bảng sự kiện doanh nghiệp, không tự kiểm được hệ số điều chỉnh; không có cột giá trị GD |
| Mã hủy niêm yết | Không có | Danh sách mã chỉ gồm mã đang niêm yết → **survivorship bias** |
| Fundamentals | P/E + EPS tăng trưởng (VCI), ngày công bố **ước tính** = cuối quý + 45 ngày, baserate chỉ dùng số đã công bố | Không có P/B; số liệu có thể đã bị điều chỉnh hồi tố |
| Engine | `market/baserate.py` (thuần Python, khung 20/60, golden khoá) | Không có engine điều kiện tổng quát, không chạy được trên cả rổ mã |
| numpy/pandas/scipy | numpy, pandas có sẵn gián tiếp; **scipy chưa cài**; chưa khai báo trong `pyproject.toml` | Khai báo 3 thư viện (chủ dự án đã cho phép) |

## Thiết kế

Segment mới `src/stats/` (thuần tính toán, không I/O) + phần nạp dữ liệu nằm ở `market`:

```
src/stats/
  __init__.py, README.md
  frame.py          # PriceFrame: pandas DataFrame OHLCV đã điều chỉnh + metadata (nguồn, giai đoạn, mã đã hủy?)
  adjust.py         # áp hệ số điều chỉnh từ sự kiện (cổ tức tiền, cổ tức cổ phiếu, thưởng, chia tách, phát hành quyền)
  pit.py            # fundamentals point-in-time: as_of(date) chỉ trả số đã công bố trước ngày đó
  conditions.py     # Condition = Pydantic discriminated union (PriceVsMA, ReturnOver, DrawdownFrom52wHigh,
                    #   VolumeRatio, ValuationPercentile, RsiBand, MarketRegime, And/Or/Not) — không eval chuỗi
  returns.py        # conditional_returns(target, condition, horizons=(5,20,60,250)) -> ConditionalReturns
  episodes.py       # chọn đợt độc lập (không chồng lấn theo horizon), baseline không điều kiện
  report.py         # ConditionalReturns/HorizonStats: n, giai đoạn, P10/P50/P90, tần suất "x/n lần",
                    #   baseline, chênh lệch, cờ n<30, plain_summary() ≤2 câu (không có từ dự báo)
```

- `conditional_returns(ticker | Universe, condition, horizons)`:
  - Tín hiệu điều kiện tính **chỉ từ dữ liệu ≤ ngày t**; lợi nhuận đo từ giá đóng cửa t → t+h.
  - Universe: gộp nhiều mã (kể cả mã đã hủy nếu có dữ liệu), báo n theo mã và tổng.
  - Đầu ra luôn kèm baseline (mọi ngày của cùng mã/rổ trong cùng giai đoạn).
- Contract import-linter mới `stats-pure`: `stats` không import segment nghiệp vụ nào (chỉ numpy/pandas/scipy/pydantic).
  `market` dùng `stats`; `readmodel`/`api`/`bot` đi qua service.
- `market/baserate.py` và golden **giữ nguyên** ở bước này; bước 2 chuyển dần sang engine mới.

## Test bắt buộc

- **Look-ahead:** điều kiện/fundamental tại ngày t không đổi khi cắt bỏ dữ liệu sau t (property test);
  fundamental công bố sau t không được dùng.
- **Giá điều chỉnh:** bộ sự kiện mẫu (cổ tức tiền, cổ tức cổ phiếu 20%, chia tách 1:2, phát hành quyền)
  → lợi nhuận qua ngày GDKHQ liên tục; so với lời giải tính tay.
- **Engine:** đợt độc lập không chồng lấn; P10/P50/P90 khớp numpy; baseline đúng; cờ n<30; Condition
  từ JSON hợp lệ / lỗi kiểu bị từ chối; Universe gộp đúng.
- **Ngôn ngữ:** `plain_summary()` không chứa "sẽ tăng/giảm", "nên mua/bán" (validator dùng chung bước 2).

## File thay đổi

- Mới: `src/stats/*`, `tests/stats/*`, `docs/plans/stats-engine-step1.md`.
- Sửa: `pyproject.toml` (numpy, pandas, scipy), `.importlinter` (root `src.stats` + contract `stats-pure`),
  `src/market/` (nạp dữ liệu cho stats: candles → PriceFrame, fundamentals → PIT, nguồn sự kiện/mã hủy
  theo quyết định bên dưới).

## Quyết định của chủ dự án (18/11/2026)

1. **Mã đã hủy niêm yết: chỉ cảnh báo.** Bước 1 không nạp mã đã hủy. Mọi kết quả theo rổ mã gắn cờ
   `survivorship_bias=True` và câu "Chỉ gồm mã đang niêm yết, kết quả có thể đẹp hơn thực tế".
   `PriceFrame` vẫn có trường `delisted_on` để bổ sung sau, không đổi API.
2. **Giá điều chỉnh: tin VCI + kiểm chéo.** Dùng giá đã điều chỉnh của VCI. Thêm bảng sự kiện doanh
   nghiệp (ngày GDKHQ, loại, tỷ lệ/tiền) và `stats/adjust.py` (có test với lời giải tính tay); hàm
   kiểm chéo so bước nhảy giá quanh ngày GDKHQ trong dữ liệu VCI với hệ số kỳ vọng, lệch thì gắn
   cảnh báo dữ liệu. Nguồn sự kiện: endpoint VCI nếu có, không có thì nhập tay.
