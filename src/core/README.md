# core

**Owner:** `core` segment
**Role:** Khép vòng phản hồi hành động của nhà đầu tư.

Chỉ còn `UserActionFeedbackListener` (`user_action_listener.py`): nhận `UserActionEvent` (SELL,
BUY, IGNORE_ALERT, MARK_REVIEWED, DEFER) và chuyển tác dụng phụ sang segment sở hữu (thesis,
watchlist, ai.memory). Mỗi tác dụng phụ mở session riêng và tự bắt lỗi. Không chứa luật nghiệp
vụ — chỉ định tuyến. Sau khi đối chiếu với lời khuyên pretrade, listener phát
`PretradeAdviceReconciledEvent` (`ai.memory.FeedbackLedger` nghe).

`UserActionEvent` đến từ `portfolio.TradeUseCase` (qua `publish_after_commit`, chỉ khi lệnh đã
commit) và từ reaction của owner (`bot/signal_reaction_listener.py`). Bảng đầy đủ:
`docs/architecture/events.md`.

Luật ranh giới: `core` được import mọi segment. Không segment nào import `core`, trừ
`platform/bootstrap.py` để đăng ký listener (contract `domain-no-adapters` cấm `core` import
`api`/`bot`).
