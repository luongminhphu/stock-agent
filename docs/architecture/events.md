# Event bus — ai phát, ai nghe

Trạng thái ngày 16/11/2026, đối chiếu với code sau đợt hoàn tất Giai đoạn 4. Nguồn rà soát ban
đầu: `docs/audit/2026-11-15/scheduler-events.md` §2. Event được khai báo ở
`src/platform/events.py`.

## Cơ chế

**Bus:** `src/platform/event_bus.py`

- Mỗi process có một `asyncio.Queue` và **một worker**. Handler của cùng một event chạy **tuần
  tự**, theo thứ tự đăng ký.
- **Cô lập lỗi:** mỗi handler được bọc `try/except` và có **timeout riêng** (mặc định 180 giây,
  đổi bằng `subscribe_handler(..., timeout=)`). Một subscriber lỗi hoặc treo không làm hỏng
  subscriber khác, và worker vẫn tiếp tục chạy.
  - Lỗi được đưa vào `dead_letters`: **có giới hạn** 200 mục, mục cũ nhất bị bỏ trước.
  - Log có cấu trúc (structlog): `event_bus.handler_failed`, `event_bus.handler_timeout`,
    `event_bus.no_handlers`.
  - `stats()` có bộ đếm `delivered`, `handler_failures`, `handler_timeouts`,
    `dedup_suppressed`, `dead_letter_total`.
- **Dedup** `(event, dedup_key)`: chỉ ghi nhận **sau khi mọi handler giao thành công**.
  - Trong lúc event còn trong hàng đợi, key được coi là “đang giao”, nên một loạt bản trùng
    vẫn gộp thành một.
  - Giao lỗi thì key được nhả ra; lần phát sau được thử lại.
- **Giao nhận:** tối đa một lần, nằm trong bộ nhớ. Sự kiện còn trong hàng đợi sẽ mất khi
  process tắt.
  - Side effect quan trọng (Discord, AI tốn tiền) chuyển dần sang bảng `outbox` (bên dưới).
    Đã chuyển: cảnh báo thesis bị vô hiệu. Còn lại: xem *Việc còn lại*.
- **Hai process, hai bus:** process `api` và `bot` không chia sẻ sự kiện với nhau. Sự kiện phát
  trong API thì chỉ subscriber của API nhận được.

**Outbox** — `src/platform/outbox.py`, bảng `outbox` (migration `0014_outbox`):

- Dành cho side effect ra ngoài (gửi Discord, gọi AI tốn tiền). Bus chỉ còn cho việc nội bộ
  không quan trọng (làm mới cache…).
- **Ghi:** `await enqueue_outbox(session, kind, dedup_key, payload)` trong **cùng transaction**
  với thay đổi nghiệp vụ.
  - Rollback thì không có dòng nào.
  - `UNIQUE(kind, dedup_key)`: ghi lại cùng khoá là no-op (`ON CONFLICT DO NOTHING`).
  - `payload` là JSON, không chứa secret.
- **Gửi:** `run_outbox_once(session_factory, handlers)`, gọi từ `bot.scheduler.OutboxWorker`
  mỗi 20 giây, mọi ngày (process bot).
  - Mỗi dòng một transaction: khoá bằng `SELECT … FOR UPDATE SKIP LOCKED` (PostgreSQL), gọi
    handler (timeout 60 giây), rồi đặt `sent_at`.
  - Giao **ít nhất một lần**: process chết giữa lúc gửi và commit thì dòng đó được gửi lại.
  - Lỗi: `attempts` + 1, lùi `available_at` theo cấp số nhân (30 giây → 1 giờ), giữ
    `last_error` ngắn, đã che secret. Sau 8 lần thì dừng thử, dòng vẫn nằm lại để xem.
  - Worker chỉ nhận các `kind` có handler trong process đó; `kind` chưa nối dây thì vẫn chờ.
- **Handler:** segment sở hữu side effect đăng ký bằng
  `register_outbox_handler(kind, fn)` lúc wiring. Handler phải raise khi gửi không được, để
  outbox thử lại.

| Kind | Ghi (cùng transaction với) | `dedup_key` | Handler (process bot) | Side effect |
|---|---|---|---|---|
| `discord.thesis_invalidated` | `thesis/thesis_review_listener.py`: review AI có `invalidation_score ≥ 0.75` | `{thesis_id}:{giờ UTC}` | `bot.InvalidationSubscriber.deliver` (cần `alert_channel_id`) | Embed Discord “Thesis invalidated”. Review chạy trong API cũng tới được Discord. |

**Phát sau commit** — `publish_after_commit(session, event)`:

- Đưa event vào hàng đợi ở hook `after_commit` của SQLAlchemy; nếu rollback thì bỏ event.
- Dùng cho mọi event mô tả thay đổi đã ghi qua `session`.
- Không dùng `await bus.publish(...)` trước `commit()`.

## Bảng sự kiện

Cột “Thời điểm phát”: ✅ sau commit · ⚠️ trước commit (còn rủi ro dual-write) · — không gắn với
transaction.

| Event | Phát | Thời điểm phát | Nghe | Side effect |
|---|---|---|---|---|
| `BriefingRequestedEvent` | **không còn nơi nào phát** | — | `briefing.BriefingListener._handle` | AI brief, commit, gửi Discord, phát `BriefingReady`. Job lịch gọi thẳng `briefing.jobs.run_scheduled_brief` → `BriefingListener.run`; lệnh `/morning_brief`, `/eod_brief` và `POST /api/v1/briefing/{phase}/generate` gọi `BriefingService` trực tiếp. Subscriber còn lại là wiring thừa (xem *Việc còn lại*). |
| `BriefingReadyEvent` | `briefing/briefing_listener.py` (sau commit và sau khi gửi Discord) | ✅ | `readmodel.CacheSubscriber` | Xoá cache brief (chỉ trong process bot) |
| `ProactiveWatchRequestedEvent` | job `proactive_watch.*` | — | `watchlist.ProactiveWatchListener` | Quét, cập nhật alert, commit, phát `AlertFired` ×N |
| `ProactiveWatchAlertFiredEvent` | `watchlist/proactive_watch_listener.py` | ✅ | `bot.ProactiveWatchSubscriber` | Gom trong 2 giây rồi gửi Discord |
| ~~`SignalDetectedEvent`~~ | — | — | — | **Đã xoá** (không ai nghe). Tín hiệu vẫn được ghi vào `signal_events`; scan vẫn gửi Discord qua `bot.WatchlistScanScheduler`. |
| `WatchlistScanCompletedEvent` | `watchlist/scan_service.py` | ⚠️ | `readmodel.CacheSubscriber` | Xoá cache |
| ~~`PortfolioSnapshotRequestedEvent`~~ / ~~`PortfolioSnapshotReadyEvent`~~ | — | — | — | **Đã xoá** cùng job `portfolio_snapshot.morning` (08:15): kết quả không ai dùng. Việc kiểm tra `PositionRisk` vẫn chạy khi brief sáng 08:30 tính P&L. |
| `PositionRiskBreachedEvent` | `portfolio/pnl_service.py` (dedup 6 giờ) | — | `bot.PositionRiskSubscriber` | Gửi Discord (chỉ khi phát trong process bot) |
| `ThesisClosedEvent` | `thesis/service.py` (`close`, `invalidate`); `watchlist/review_outcome_reactor.py` | ✅ `publish_after_commit` | `thesis.PostMortemService`; `readmodel.CacheSubscriber` | AI post-mortem qua `ai.agents.PostMortemAgent`, phát `PostMortemReady`; xoá cache màn thesis (D-28) |
| `ThesisPostMortemReadyEvent` | `thesis/post_mortem_service.py` | — | `ai.MemoryInjectionListener`; `bot.PostMortemSubscriber` | Ghi memory; gửi embed Discord (chỉ khi phát trong bot) |
| `ThesisReviewRequestedEvent` | `thesis/decision_service.py` | ✅ | `thesis.ThesisReviewListener` | AI review. Nếu thesis bị vô hiệu thì ghi outbox `discord.thesis_invalidated` **trong cùng transaction** với review (S-01). |
| ~~`ThesisInvalidatedEvent`~~ | — | — | — | Không còn phát; cảnh báo Discord đi qua outbox (bảng trên). |
| `UserActionEvent` | `portfolio/trade_usecase.py` ✅ `publish_after_commit`; `bot/signal_reaction_listener.py` (chỉ owner, `await`) | ✅ | `core.UserActionListener`; `readmodel.CacheSubscriber` | Đóng thesis, đổi ưu tiên watchlist, ghi memory; xoá cache `thesis_detail`/`stats`/`attention`/`recent_signals` (D-28) |
| `PretradeAdviceReconciledEvent` | `core/user_action_listener.py` | ✅ | `ai.memory.FeedbackLedger` | Ghi `UserBehaviorLog` |
| `BriefFeedbackRecordedEvent` | `briefing/service.py` | ✅ `publish_after_commit` | `ai.memory.FeedbackLedger`; `readmodel.CacheSubscriber` | Ghi `UserBehaviorLog`; xoá cache `brief_latest` của user (D-27) |

## Sơ đồ

```mermaid
flowchart LR
  subgraph BOT[process bot]
    J3[job briefing.*] -->|gọi trực tiếp| BL[briefing.BriefingListener.run]
    BL -->|AI + DB + Discord| D[(Discord)]
    BL -->|BriefingReady ✅| CS[readmodel.CacheSubscriber]
    J7[job proactive_watch.*] -->|ProactiveWatchRequested| PWL[watchlist.ProactiveWatchListener]
    PWL -->|AlertFired ✅| PWS[bot.ProactiveWatchSubscriber] --> D
    J6[job watchlist.scan] --> SS[watchlist.ScanService]
    SS -->|ScanCompleted ⚠️| CS
    DS[thesis.DecisionService] -->|ThesisReviewRequested ✅| TRL[thesis.ThesisReviewListener]
    TRL -->|review + outbox, một commit| OB[(outbox)]
    OB --> OW[bot.OutboxWorker → InvalidationSubscriber] --> D
    TRL -.->|reactor: ThesisClosed ✅| PM
    TS[thesis.ThesisService.close/invalidate] -->|ThesisClosed ✅| PM[thesis.PostMortemService → ai.PostMortemAgent]
    PM -->|PostMortemReady| MIL[ai.MemoryInjectionListener]
    PM -->|PostMortemReady| PMS[bot.PostMortemSubscriber] --> D
    TU[portfolio.TradeUseCase / reaction owner] -->|UserAction ✅| UAL[core.UserActionListener]
    UAL -->|PretradeAdviceReconciled ✅| FL[ai.memory.FeedbackLedger]
  end
  subgraph API[process api — bus riêng]
    TS2[ThesisService.close qua API] -->|ThesisClosed ✅| PM2[PostMortemService]
    PM2 -.->|không có subscriber bot| X3((embed Discord bị mất))
  end
```

## Quy tắc khi thêm event

1. Event mô tả thay đổi đã ghi DB → `publish_after_commit(session, ...)`.
2. Handler phải idempotent: có thể chạy lại mà không gửi trùng hay ghi trùng.
3. Handler gọi AI hoặc gửi Discord phải có timeout và tự bắt lỗi.
4. Event không có subscriber là lỗi wiring: hoặc xoá event, hoặc thêm subscriber.
5. Ghi vào bảng ở trên trong cùng PR.

## Việc còn lại (mỗi mục một PR backend)

- **`BriefingRequestedEvent`:** không còn nơi phát. Hoặc xoá event và subscriber
  `BriefingListener._handle`, hoặc cho lệnh thủ công dùng lại đường này (quy tắc 4).

- **A-02 / S-04:**
  - ✅ `TradeUseCase`: `UserActionEvent` qua `publish_after_commit`; replay sau SELL qua
    `spawn_after_commit` (session riêng, giữ tham chiếu task, bỏ qua khi rollback).
  - ✅ `BriefFeedbackRecordedEvent` qua `publish_after_commit`; reaction ⏭️ (`bot`) được
    `await` trực tiếp (không có ghi DB trước nó).
- **Scan events:**
  - Phát sau commit.
  - Bỏ `session.rollback()` giữa transaction ở `scan_service.py:598`.
- **Outbox:**
  - ✅ Bảng `outbox`, `enqueue_outbox`, `run_outbox_once` (`FOR UPDATE SKIP LOCKED`, backoff).
  - ✅ Mẫu tham chiếu: cảnh báo thesis bị vô hiệu (`discord.thesis_invalidated`).
  - Còn lại: chuyển dần các side effect gửi Discord khác (alert proactive watch, position risk,
    embed post-mortem) và AI post-mortem sang outbox. Việc này giải
    quyết chuyện API và bot dùng hai bus khác nhau, và chuyện mất sự kiện khi deploy.
  - Còn lại: job dọn dòng đã gửi quá 30 ngày.
- **Event không ai nghe:**
  - ✅ Đã xoá `SignalDetectedEvent` (và `ThesisInvalidatedEvent`, nay đi qua outbox).
  - ✅ Đã xoá job `portfolio_snapshot.morning` và `PortfolioSnapshotRequested/ReadyEvent`.
- **Dedup:** ✅ chỉ ghi dedup sau khi giao thành công; ✅ `dead_letters` có giới hạn; ✅ timeout
  cho từng handler; ✅ log structlog. Còn lại: đưa số dead letter vào `/ready`; tách worker
  riêng cho handler gọi AI (head-of-line blocking).
