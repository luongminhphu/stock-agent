# portfolio segment

## Owner
`portfolio` segment.

## Responsibility
Tracks the investor's open positions, trade history, and P&L.
This is the write-side and read-side for everything the investor *owns*.

## Boundary rules
- **Owns**: `Position`, `Trade` lifecycle (open, close, correct).
- **Consumes**: `market.QuoteService` for realtime prices (best-effort only).
- **Does NOT own**: thesis logic — `thesis_id` is an optional FK reference only.
- **Does NOT send**: Discord notifications — that is `bot` adapter concern.
- **Does NOT import from**: `ai`, `thesis`, `watchlist`, `briefing`, `bot`, `api`, `readmodel`.
  `portfolio-independent` (thesis/watchlist/briefing/ai) and `domain-no-adapters` (bot/api) are
  blocking import-linter contracts; thesis and watchlist data are reached through the injected
  ports in `ports.py`.

## Dependency direction
```
bot / briefing / ai
        ↓
  portfolio  ←  market (QuoteService, prices only)
        ↓
    platform
```

## Public surface (import from `src.portfolio`)

| Symbol | Type | Description |
|---|---|---|
| `PortfolioService` | write-side service | buy, sell, correct_trade, edit_position, list_open, link_thesis (typed errors: `ThesisAlreadyLinkedError`, `LinkedThesisNotFoundError`, `ThesisNotOwnedError`, `ThesisTickerMismatchError`) |
| `PnlService` | read-side service | unrealized PnL, realized summary, history |
| `get_portfolio_context()` | async factory | **single entry point for AI / briefing** |
| `PortfolioContext` | dataclass | immutable snapshot returned by factory |
| `PositionSummary` | dataclass | per-position data inside PortfolioContext |
| `PortfolioPnl` | dataclass | full PnL snapshot from PnlService |
| `PositionPnl` | dataclass | per-position PnL |
| `RealizedSummary` | dataclass | realized P&L summary |
| `DividendType` | enum | cash / stock dividend for adapters |

Not re-exported, imported from their module: `trade_usecase.TradeUseCase`,
`derivative_service.DerivativePositionService` (incl. `book_view` for the futures book),
`round_trips` (`pair_round_trips`, `RoundTripService.closed_trades`: FIFO closed round trips as
`stats.decisions.ClosedTrade`, fees and ADJUST included, for the decision log),
`deriv_sim_service`, `eod_snapshot_service` (`EodSnapshotService`,
`refresh_snapshot_after_commit`), `position_sizing_service.PositionSizingService`.

## Trades and side effects

- One open position per (user, ticker): partial unique index (migration
  `0005_positions_open_unique`) and `SELECT … FOR UPDATE` on the position row for buy/sell (D-01).
- `TradeUseCase` is the single orchestration point for buy/sell from the API and the bot.
  `UserActionEvent` is published with `publish_after_commit`; the post-SELL replay is started with
  `spawn_after_commit` (own session), so a rolled-back trade triggers nothing (A-02 / S-04).
- `TradeUseCase.after_commit` refreshes today's position snapshot
  (`refresh_snapshot_after_commit`) once the trade is committed.
- `PortfolioSnapshotListener` and `PortfolioSnapshotRequested/ReadyEvent` were removed together
  with the unused `portfolio_snapshot.morning` job.

## AI / briefing integration

Downstream segments (`ai`, `briefing`) **must** use `get_portfolio_context()` — 
do not import `Position` or `Trade` ORM models directly from outside this segment.

```python
from src.portfolio import get_portfolio_context, PortfolioContext

async with AsyncSessionLocal() as session:
    ctx: PortfolioContext = await get_portfolio_context(
        session,
        user_id="user_123",
        include_prices=False,  # True for briefing; False for hot AI paths
    )
```

`get_portfolio_context()` always succeeds — returns an empty `PortfolioContext`
(`has_positions=False`) when the user has no open positions.

## Internal structure

```
portfolio/
  __init__.py                ← public surface + get_portfolio_context() factory
  models.py                  ← Position, Trade, snapshots, derivatives ORM models + PortfolioContext
  service.py                 ← write-side: buy, sell, correct_trade, edit_position, link_thesis
  trade_usecase.py           ← buy/sell orchestration for api + bot (events after commit)
  pnl_service.py             ← read-side: PnL calculations (prices via Quote.settled_price)
  round_trips.py             ← read-side: FIFO closed round trips (decision-log input)
  eod_snapshot_service.py    ← EOD and after-trade position snapshots
  position_sizing_service.py ← fixed-fractional sizing
  derivative_service.py      ← VN30F positions, book_view
  deriv_sim_service.py       ← derivatives paper-trading simulator
  ai_context.py              ← PortfolioAIContextSource (implements ai.context_ports)
  jobs.py                    ← scheduled jobs: portfolio.eod_snapshot (15:20 ICT), deriv.sim
  repository.py              ← DB queries (never imported by api/bot)
  ports.py                   ← ThesisLookup / SignalLookup Protocols; adapters live in
                               thesis/portfolio_lookup.py and watchlist/portfolio_signal_lookup.py,
                               wired by platform.bootstrap (default_thesis_lookup /
                               default_signal_lookup resolve them lazily)
```

Known gap: the "unlock date must be in the future" rule for `edit_position` lives only in the
bot cog (audit A-20).

## Not yet implemented (Wave 4+)
- `performance.py` — portfolio-level analytics (sector exposure, win rate, Sharpe)
- Multi-user support — currently `user_id` is passed through but scheduler is single-user
