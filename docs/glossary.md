# Thuật ngữ chứng khoán — bảng chuẩn (glossary)

Quyết định của chủ dự án (16/11/2026): **thuật ngữ chuyên ngành chứng khoán dùng tiếng Anh theo
chuẩn quốc tế**; câu chữ, nút, thông báo, trạng thái rỗng/lỗi, hướng dẫn **vẫn tiếng Việt có dấu**.
Áp dụng cho giao diện `/app`, nhãn do backend trả về cho `/app`, Discord (embed, slash command) và
văn bản AI sinh ra (brief, giải thích).

Bảng này là nguồn sự thật duy nhất. Thêm thuật ngữ mới thì thêm vào đây trong cùng PR, kèm định
nghĩa cho người mới trong `src/glossary/terms_vi.py` (test `tests/glossary/test_terms_coverage.py`).

## Quy tắc

1. Thuật ngữ trong bảng dưới viết đúng như cột **English**, kể cả hoa/thường (`P&L`, `Stop-loss`,
   `Avg cost`). Không dịch ngược trong cùng một màn.
2. Câu tiếng Việt vẫn giữ ngữ pháp tiếng Việt, chỉ thay thuật ngữ:
   “Chưa có **Plan** nào đang mở.”, “7/11 lần có lãi · **Base rate**”, “Giá chạm **Stop-loss**”.
3. Định dạng số giữ kiểu Việt Nam (`25.000`, `−2,14%`, dấu `−` thật) — không đổi.
4. Quy ước màu giá VN không đổi; chữ đi kèm dùng `Ceiling` / `Floor` / `Ref` thay cho trần / sàn /
   tham chiếu, vẫn luôn kèm dấu `+`/`−` hoặc mũi tên.
5. Tên định danh trong code, khoá JSON, giá trị enum lưu DB **không đổi** (chỉ đổi nhãn hiển thị).
6. Giá trị enum AI trả về (`BULLISH`, `BEARISH`, `NEUTRAL`, `WATCHLIST`…) giữ nguyên trong code,
   schema và chỗ hiển thị trực tiếp giá trị đó (quyết định của chủ dự án, 16/11/2026).
7. Chữ viết tắt sàn/chỉ số giữ nguyên: HOSE, HNX, UPCoM, VN-Index, VN30, VN30F1M, RSI, ATR, MA, NAV.

## Bảng thuật ngữ

### Danh mục, lệnh, vị thế

| Tiếng Việt (cũ) | English |
|---|---|
| Danh mục (đầu tư) | Portfolio |
| Theo dõi / Danh sách theo dõi | Watchlist |
| Mã / Mã cổ phiếu | Ticker |
| Vị thế | Position |
| Mua (phái sinh) / Bán (phái sinh) | Long / Short |
| Giá vốn (bình quân) | Avg cost |
| Giá vào | Entry |
| Giá khớp / giá thực hiện | Fill price |
| Mục tiêu | Target |
| Cắt lỗ / Mức sai / Mức chấp nhận sai | Stop-loss |
| Chốt lời | Take-profit |
| Lãi/lỗ | P&L |
| Lãi/lỗ tạm tính | Unrealized P&L |
| Lãi/lỗ đã chốt | Realized P&L |
| Tài sản ròng | NAV |
| Chia tách cổ phiếu | Stock split |
| Cổ tức bằng cổ phiếu / thưởng cổ phiếu | Stock dividend |
| Cổ tức | Dividend |
| Định cỡ vị thế | Position sizing |
| Rủi ro mỗi lệnh | Risk per trade |
| Tỷ lệ lời/lỗ | Reward/Risk (R:R) |

### Thị trường, giá

| Tiếng Việt (cũ) | English |
|---|---|
| Thị trường | Market |
| Phiên | Session |
| Giá tham chiếu | Ref |
| Giá trần / trần | Ceiling |
| Giá sàn / sàn | Floor |
| Giá đóng cửa | Close |
| Giá mở cửa / cao / thấp | Open / High / Low |
| Biên độ | Price band |
| Thanh khoản | Liquidity |
| Vốn hoá | Market cap |
| Biến động (độ) | Volatility |
| Bản đồ nhiệt | Heatmap |
| Ngành | Sector |
| Chỉ số | Index |
| Khối ngoại | Foreign flow |
| Sức mạnh tương đối | Relative strength |
| Dẫn đầu / Cải thiện / Suy yếu / Tụt hậu (RRG) | Leading / Improving / Weakening / Lagging |
| Hỗ trợ / Kháng cự | Support / Resistance |
| Đường trung bình | Moving average (MA) |

### Phái sinh (HĐTL VN30)

| Tiếng Việt (cũ) | English |
|---|---|
| Phái sinh | Derivatives |
| Hợp đồng (tương lai) | Contract (Futures) |
| Đáo hạn / Kỳ hạn | Expiry |
| Ký quỹ | Margin |
| Phòng hộ | Hedge |
| Chênh lệch cơ sở | Basis |
| Hệ số phòng hộ | Hedge ratio |
| Giá thanh toán cuối ngày | Settlement price |
| Giả lập | Simulator |
| Sổ (vị thế phái sinh) | Book |
| Sổ theo tín hiệu / sổ đánh ngược (Follow / Fade) | Thuận Signal / Ngược Signal |
| Đóng vị thế cuối phiên (14:25, Simulator chỉ trong ngày) | Đóng cuối ngày (`eod`) |

Tên Book của Simulator là ngoại lệ có chủ đích (quyết định của chủ dự án, 18/11/2026): “Thuận
Signal / Ngược Signal” dễ hiểu hơn “Follow / Fade”. Giá trị lưu DB vẫn là `base` / `fade`, chế độ
vẫn là `follow` / `fade` / `auto`. Long / Short giữ nguyên.

### Tiền lệ, luận điểm, kế hoạch

| Tiếng Việt (cũ) | English |
|---|---|
| Tiền lệ / thống kê tiền lệ | Base rate |
| Đợt tiền lệ | Sample (số đợt: `n`) |
| Xác suất | Probability |
| Độ tin cậy | Confidence |
| Luận điểm (đầu tư) | Thesis |
| Giả định | Assumption |
| Chất xúc tác | Catalyst |
| Kế hoạch (nắm giữ) | Plan |
| Đèn kế hoạch | Plan status |
| Kiểm tra trước lệnh | Pre-trade check |
| Tín hiệu | Signal |
| Cảnh báo | Alert |
| Đại hội cổ đông (ĐHCĐ) | AGM |
| Sự kiện doanh nghiệp | Corporate action |
| Kết quả kinh doanh quý | Quarterly earnings |
| Nghiêng mua / Trung tính / Nghiêng tránh | Lean buy / Neutral / Lean avoid (app không dự báo: không dùng Bullish/Bearish) |
| Tích cực / Tiêu cực | Positive / Negative |
| Kiểm chứng (độ chính xác) | Backtest / Accuracy |

### Hiệu quả giao dịch (Simulator)

| Tiếng Việt (cũ) | English |
|---|---|
| Giá trị tài khoản (Realized + Unrealized P&L) | NAV (không dùng “Equity”) |
| Tỷ lệ thắng | Win rate (luôn kèm `n`) |
| Hệ số lãi/lỗ | Profit factor |
| Lãi kỳ vọng mỗi lệnh | Expectancy |
| Sụt giảm (lớn nhất) | Drawdown / Max drawdown |

## Giữ tiếng Việt

Từ thông dụng, không phải thuật ngữ chuyên ngành, viết tiếng Việt (quyết định của chủ dự án,
18/11/2026: chỉ thuật ngữ chuyên ngành thật sự giữ tiếng Anh; các từ dưới đây trước đây bị dịch
sang tiếng Anh, nay trả lại tiếng Việt). Giá trị lưu DB / enum (`BUY` / `SELL`…) không đổi.

| Viết (tiếng Việt) | Không viết |
|---|---|
| Mua / Bán (nút, chip, tiêu đề hộp thoại, ô bảng, thông báo) | Buy / Sell |
| Đang nắm | Holding |
| Tiền mặt | Cash |
| Tỷ trọng | Weight |
| Lợi nhuận | Return |
| Phí / Thuế | Fee / Tax |
| Khối lượng; nhãn ô nhập: Số lượng; tiêu đề cột bảng hẹp: KL | Volume, Qty |
| Giá trị GD | Turnover |
| SL bị khoá | Locked qty |
| SL bán được | Sellable qty |

Lệnh phái sinh vẫn là **Long / Short** (bảng trên). Giữ cụm chuyên ngành có từ này:
`Avg cost`, `Realized P&L`, `Position sizing`, `Risk per trade`.

Các từ chung khác cũng giữ tiếng Việt: Hôm nay, Nhật ký (quyết định), Bài học,
Ghi chú, Lý do, Chi tiết, Lưu / Hủy / Sửa / Xoá / Đóng / Thử lại, Đang tải… / Đang lưu…, mọi thông
báo lỗi và câu hướng dẫn, tên trạng thái chung (Đúng / Sai / Một phần / Không kết luận).
