"""Help command — data definitions.

Owner: bot segment.
File này là source of truth cho toàn bộ nội dung /help.
Khi thêm/bớt/sửa command, chỉ cần chỉnh sửa file này.
Không chứa Discord UI logic.

Categories:
    📈 market    — Market & Analysis
    📊 stats     — Base rate & thống kê
    📋 thesis    — Thesis & Research
    🧠 decision  — Decision & Learning
    💼 portfolio — Portfolio & Watchlist
    📖 glossary  — Thuật ngữ & cấp độ giải thích
    ⚙️ system    — System
"""

from __future__ import annotations

from typing import TypedDict

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------


class CommandEntry(TypedDict):
    usage: str
    description: str
    example: str | None


class GroupEntry(TypedDict):
    label: str  # tên hiển thị trên dropdown
    emoji: str
    colour: int  # discord.Color int
    intro: str  # 1-line mô tả nhóm
    commands: list[CommandEntry]


# ---------------------------------------------------------------------------
# Data — cập nhật đây khi thêm/bớt command
# ---------------------------------------------------------------------------

HELP_DATA: dict[str, GroupEntry] = {
    # -----------------------------------------------------------------------
    # 📈 Market & Analysis
    # /quote, /quote_bulk, /morning_brief, /eod_brief
    # -----------------------------------------------------------------------
    "market": {
        "label": "Market & Analysis",
        "emoji": "📈",
        "colour": 0x0078D7,
        "intro": "Tra giá realtime và bản tin Market.",
        "commands": [
            {
                "usage": "/quote <ticker>",
                "description": "Giá realtime cho một Ticker (HOSE/HNX/UPCoM).",
                "example": "/quote HPG",
            },
            {
                "usage": "/quote_bulk <tickers>",
                "description": "Giá cho nhiều Ticker cùng lúc, cách nhau dấu phẩy (tối đa 10).",
                "example": "/quote_bulk HPG,VNM,FPT",
            },
            {
                "usage": "/morning_brief",
                "description": "Bản tin buổi sáng: tổng quan Market, Watchlist highlight, macro/Sector context.",
                "example": None,
            },
            {
                "usage": "/eod_brief",
                "description": "Bản tin cuối Session: diễn biến ngày, phân tích Watchlist, điểm cần theo dõi ngày mai.",
                "example": None,
            },
        ],
    },
    # -----------------------------------------------------------------------
    # 📊 Base rate & thống kê (StatsService, không dự báo)
    # /baserate, /drawdown, /valuation, /volregime, /liquidity, /event, /seasonality, /breadth
    # -----------------------------------------------------------------------
    "stats": {
        "label": "Base rate & thống kê",
        "emoji": "📊",
        "colour": 0x3498DB,
        "intro": "Thống kê lịch sử: tóm tắt trước, số liệu sau. Không phải dự báo hay khuyến nghị.",
        "commands": [
            {
                "usage": "/baserate <ticker> [dieu_kien] [khung]",
                "description": "Base rate sau một điều kiện (giảm ≥20% từ đỉnh, MA200, MA50, khối lượng, RSI).",
                "example": "/baserate HPG dieu_kien:Giảm ≥20% từ đỉnh 250 phiên",
            },
            {
                "usage": "/drawdown <ticker>",
                "description": "Drawdown hiện tại so với lịch sử và số phiên về lại đỉnh.",
                "example": "/drawdown FPT",
            },
            {
                "usage": "/valuation <ticker>",
                "description": "P/E so với lịch sử của chính Ticker và các mã cùng Sector.",
                "example": "/valuation VCB",
            },
            {
                "usage": "/volregime <ticker>",
                "description": "Mức Volatility hiện tại và những gì đã xảy ra ở cùng mức.",
                "example": "/volregime SSI",
            },
            {
                "usage": "/liquidity <ticker> [gia_tri_vi_the]",
                "description": "Liquidity: ADTV, số phiên ước tính để thoát một Position.",
                "example": "/liquidity HPG gia_tri_vi_the:5000000000",
            },
            {
                "usage": "/event <ticker> <loai>",
                "description": "Diễn biến giá sau Quarterly earnings hoặc ngày GDKHQ.",
                "example": "/event MWG loai:Quarterly earnings",
            },
            {
                "usage": "/seasonality <ticker>",
                "description": "Tháng và thứ trong tuần, có hiệu chỉnh kiểm định nhiều lần.",
                "example": "/seasonality VNM",
            },
            {
                "usage": "/breadth",
                "description": "Độ rộng Market của rổ VN30: số mã trên MA50/MA200, tăng/giảm.",
                "example": None,
            },
        ],
    },
    # -----------------------------------------------------------------------
    # 📋 Thesis & Research
    # /thesis add/list/close, /review_thesis, /conviction
    # -----------------------------------------------------------------------
    "thesis": {
        "label": "Thesis & Research",
        "emoji": "📋",
        "colour": 0x7B2FBE,
        "intro": "Tạo, theo dõi, review AI và stress-test Thesis của bạn.",
        "commands": [
            {
                "usage": "/thesis add <ticker> <title> <entry_price> <target_price> <stop_loss> [summary]",
                "description": "Tạo Thesis mới với Entry, Target, và Stop-loss.",
                "example": "/thesis add HPG Thesis Q2 45000 60000 40000",
            },
            {
                "usage": "/thesis list [status]",
                "description": "Xem danh sách Thesis. Status: `active` (default), `paused`, `closed`, `invalidated`, `all`.",
                "example": "/thesis list active",
            },
            {
                "usage": "/thesis close <thesis_id> <reason>",
                "description": "Đóng Thesis (`closed` = đạt Target/exit) hoặc huỷ (`invalidated` = Thesis không còn valid).",
                "example": "/thesis close 12 closed",
            },
            {
                "usage": "/review_thesis <thesis_id>",
                "description": "Chạy AI review: verdict (Bullish/Bearish/Neutral/Watchlist), risk Signal, next watch items, Confidence score.",
                "example": "/review_thesis 12",
            },
            {
                "usage": "/conviction <ticker> [limit]",
                "description": (
                    "Xem Conviction Score Timeline: lịch sử health score qua các snapshot, "
                    "trend (📈 Improving / 📉 Declining / ➡️ Stable), breakdown 4 dimensions "
                    "(Assumptions · Catalysts · Risk/Reward · AI Confidence), "
                    "và verdict + confidence của AI review gần nhất. "
                    "`limit` = số snapshot tối đa (5–50, mặc định 20)."
                ),
                "example": "/conviction VCB",
            },
        ],
    },
    # -----------------------------------------------------------------------
    # 🧠 Decision & Learning
    # /log_decision, /replay, /lessons
    # -----------------------------------------------------------------------
    "decision": {
        "label": "Decision & Learning",
        "emoji": "🧠",
        "colour": 0x2980B9,
        "intro": "Ghi lại quyết định đầu tư và để AI phân tích outcome sau horizon để rút ra bài học.",
        "commands": [
            {
                "usage": "/log_decision <thesis_id> <action> <rationale> [horizon_days]",
                "description": (
                    "Ghi lại quyết định BUY/SELL/HOLD/ADD/REDUCE tại thời điểm thực tế. "
                    "Hệ thống đóng băng giá và Thesis score hiện tại. "
                    "Sau `horizon_days` ngày (mặc định 30), outcome sẽ được evaluate tự động."
                ),
                "example": "/log_decision 5 BUY Breakout volume xác nhận, Thesis còn valid 30",
            },
            {
                "usage": "/replay <decision_id>",
                "description": (
                    "AI phân tích một quyết định đã qua horizon: so sánh Entry với giá thực tế, "
                    "verdict CORRECT/INCORRECT/MIXED, những gì đúng/sai, key lesson, pattern phát hiện, "
                    "và gợi ý điều chỉnh cho lần sau. "
                    "Lấy `decision_id` từ output của `/log_decision`."
                ),
                "example": "/replay 3",
            },
            {
                "usage": "/lessons [ticker] [limit]",
                "description": (
                    "Xem tổng hợp bài học AI đã rút ra từ các quyết định đã replay. "
                    "Mỗi bài học kèm verdict (CORRECT/INCORRECT/MIXED), pattern phát hiện, "
                    "và ngày ra quyết định. "
                    "`ticker` để lọc theo Ticker cụ thể. `limit` tối đa 50, mặc định 10."
                ),
                "example": "/lessons VCB 5",
            },
        ],
    },
    # -----------------------------------------------------------------------
    # 💼 Portfolio & Watchlist
    # /buy, /sell, /correct_trade, /portfolio, /history
    # /watchlist add/remove/list/scan/alert, /pretrade
    # -----------------------------------------------------------------------
    "portfolio": {
        "label": "Portfolio & Watchlist",
        "emoji": "💼",
        "colour": 0x2ECC71,
        "intro": "Ghi nhận giao dịch, theo dõi P&L, quản lý Watchlist và Pre-trade check trước khi vào lệnh.",
        "commands": [
            {
                "usage": "/buy <ticker> <qty> <price> [note]",
                "description": "Ghi nhận lệnh mua vào Portfolio. Tự động tính Avg cost khi mua thêm.",
                "example": "/buy VCB 1000 85000",
            },
            {
                "usage": "/sell <ticker> <qty> <price> [note]",
                "description": "Ghi nhận lệnh bán. Hiển thị Realized P&L ngay sau khi bán.",
                "example": "/sell VCB 500 92000",
            },
            {
                "usage": "/correct_trade <trade_id> <new_price>",
                "description": (
                    "Sửa Fill price sai của một BUY trade và tính lại Avg cost (VWAP). "
                    "Lấy trade_id từ `/history` (hiển thị `#ID` cạnh mỗi BUY) "
                    "hoặc footer của lệnh `/buy`. "
                    "Chỉ áp dụng cho BUY trade trên Position đang mở."
                ),
                "example": "/correct_trade 42 85000",
            },
            {
                "usage": "/portfolio [ticker] [view]",
                "description": (
                    "Xem Portfolio hiện tại. "
                    "**view=trades** (mặc định): Unrealized P&L theo giao dịch thực tế, "
                    "có thể lọc theo `ticker` cụ thể. "
                    "**view=thesis**: góc nhìn conviction — verdict AI (🐂 BULLISH / 🐻 BEARISH / ⚖️ NEUTRAL / 👁 WATCHLIST), "
                    "health score, P&L tính từ Entry của Thesis và giá realtime."
                ),
                "example": "/portfolio view:thesis",
            },
            {
                "usage": "/history [ticker]",
                "description": (
                    "Lịch sử giao dịch đã thực hiện (20 lệnh gần nhất). "
                    "BUY trade hiển thị `#ID` để dùng với `/correct_trade`. "
                    "Kèm tổng kết Realized P&L và win rate."
                ),
                "example": "/history VCB",
            },
            {
                "usage": "/watchlist add <ticker> [note]",
                "description": "Thêm Ticker vào Watchlist, kèm ghi chú tuỳ chọn.",
                "example": "/watchlist add VNM Theo dõi breakout",
            },
            {
                "usage": "/watchlist remove <ticker>",
                "description": "Xoá Ticker khỏi Watchlist.",
                "example": "/watchlist remove VNM",
            },
            {
                "usage": "/watchlist list",
                "description": "Hiển thị toàn bộ Watchlist kèm giá realtime.",
                "example": None,
            },
            {
                "usage": "/watchlist scan",
                "description": "Quét Signal kỹ thuật và kiểm tra Alert đang active trên toàn bộ Watchlist.",
                "example": None,
            },
            {
                "usage": "/watchlist alert <ticker> <condition> <threshold>",
                "description": (
                    "Đặt Alert giá/thay đổi/khối lượng. Condition: "
                    "`price_above`, `price_below`, `change_pct_up`, `change_pct_down`, `volume_spike`."
                ),
                "example": "/watchlist alert HPG price_above 55000",
            },
            {
                "usage": "/pretrade <ticker> [action] [quantity]",
                "description": (
                    "Thẻ Base rate cho lệnh sắp đặt (Mua / Bán / Giảm / Giữ): tóm tắt, "
                    "thống kê lịch sử (Base rate, Drawdown, Liquidity, Volatility), các kiểm "
                    "tra rủi ro cố định, điều kiện sai của Thesis, Position sizing (khi mua) "
                    "và phần diễn giải. Thống kê lịch sử, không phải dự báo hay khuyến nghị."
                ),
                "example": "/pretrade HPG action:Bán toàn bộ quantity:1000",
            },
        ],
    },
    # -----------------------------------------------------------------------
    # 📖 Thuật ngữ (glossary, step 3)
    # /hoi, /settings level
    # -----------------------------------------------------------------------
    "glossary": {
        "label": "Thuật ngữ",
        "emoji": "📖",
        "colour": 0x3498DB,
        "intro": (
            "Giải thích thuật ngữ bằng tiếng Việt thông thường. Embed thống kê, Pre-trade và "
            "Brief liệt kê thuật ngữ ở footer và có nút 📖 Giải thích (chỉ bạn thấy)."
        ),
        "commands": [
            {
                "usage": "/hoi <thuat_ngu>",
                "description": (
                    "Định nghĩa một câu, ví dụ đời thường, vì sao quan trọng và cấp độ của một "
                    "thuật ngữ. Gõ vài chữ để chọn từ gợi ý, có dấu hay không dấu đều được."
                ),
                "example": "/hoi thuat_ngu:Base rate",
            },
            {
                "usage": "/settings level [cap_do]",
                "description": (
                    "Cấp độ giải thích Cơ bản (mặc định) hoặc Chuyên sâu, dùng chung với web. "
                    "Bỏ trống để xem cấp hiện tại."
                ),
                "example": "/settings level cap_do:Chuyên sâu",
            },
        ],
    },
    # -----------------------------------------------------------------------
    # ⚙️ System
    # /health, /run_replay_scheduler
    # -----------------------------------------------------------------------
    "system": {
        "label": "System",
        "emoji": "⚙️",
        "colour": 0x7F8C8D,
        "intro": "Kiểm tra trạng thái hệ thống và các công cụ quản trị dành cho bot owner.",
        "commands": [
            {
                "usage": "/health",
                "description": (
                    "Kiểm tra trạng thái hệ thống: kết nối database, market data adapter, "
                    "AI client, và Discord bot runtime. "
                    "Hiển thị ✅ / ⚠️ / ❌ cho từng thành phần kèm latency."
                ),
                "example": None,
            },
            {
                "usage": "/run_replay_scheduler",
                "description": (
                    "Kích hoạt DecisionReplayScheduler thủ công ngoài giờ cron. "
                    "Tìm tất cả decision đã đến hạn horizon, evaluate outcome, chạy ReplayAgent, "
                    "và lưu lesson. Hữu ích để test hoặc recovery sau downtime. "
                    "(Chỉ dành cho bot owner.)"
                ),
                "example": None,
            },
        ],
    },
}

_OVERVIEW_COLOUR: int = 0x4F8EF7
