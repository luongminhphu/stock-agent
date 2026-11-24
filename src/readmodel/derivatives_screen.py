"""DerivativesScreenQuery — one read for the /app "Phái sinh" screen
(GET /api/v2/screens/derivatives), plus ``hedge_view`` shared with /api/v1/derivatives/hedge.

Owner: readmodel. Read-only; no AI. Calculations (P&L, margin, basis, hedge) stay in
market.derivatives / portfolio.derivative_service — this module only assembles them.

Stage 1 (concurrent): contracts snapshot, basis history, VN30 precedents, futures book,
stock positions. Stage 2 (needs the snapshot): marks for the book and the hedge plan.
Stage 3 (only with an injected ``stats_service``): VN30 precedent stories from the ``vn30``
report and ``basis`` stats already fetched; none when ``vn30`` failed.
Failures → ``partial`` (contracts, basis, vn30, book, hedge, stories); no exception text.
Ratios are fractions (v2).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import date
from typing import Any

from src.market.derivatives import IM_RATE_DEFAULT, hedge_plan
from src.platform.logging import get_logger
from src.readmodel.stories_query import StoryLoader
from src.readmodel.ticker_screen import evidence_out
from src.stats.stories import BasisInput

logger = get_logger(__name__)

# Optional stories step: a slow fundamentals source must not hold up the screen.
STORIES_BUDGET_S = 6.0


class HedgeUnavailableError(Exception):
    """Neither the contract price nor the VN30 level is available."""


async def hedge_view(
    positions: list[Any],
    quote_service: Any,
    deriv_service: Any,
    snap: dict[str, Any],
    *,
    ratio: float = 1.0,
    series: str = "F1M",
) -> dict[str, Any] | None:
    """Short-VN30F hedge for open stock positions (beta 120 sessions). None = no positions.

    Moved from the v1 route unchanged: missing quotes fall back to the average cost; a
    missing contract price uses the VN30 level as a proxy (flagged).
    """
    if not positions:
        return None
    tickers = [p.ticker.upper() for p in positions]
    try:
        quotes = {q.ticker.upper(): q for q in await quote_service.get_bulk_quotes(tickers)}
    except Exception:  # noqa: BLE001 — thiếu giá → dùng giá vốn
        quotes = {}
    betas = await deriv_service.betas(tickers)
    holdings = []
    for p in positions:
        t = p.ticker.upper()
        px = quotes[t].settled_price if t in quotes else p.avg_cost
        holdings.append((t, float(p.qty) * px, betas.get(t)))
    row = next(c for c in snap["contracts"] if c["series"] == series)
    proxy = row["price"] is None
    fut_px = row["price"] if not proxy else snap["vn30"]
    if not fut_px:
        raise HedgeUnavailableError
    plan = hedge_plan(
        holdings,
        fut_px,
        row["code"],
        hedge_ratio=ratio,
        index_level=snap["vn30"],
        im_rate=IM_RATE_DEFAULT,
    )
    return vars(plan) | {
        "holdings": [vars(h) for h in plan.holdings],
        "price_is_index_proxy": proxy,
    }


def marks_from(snap: dict[str, Any] | None) -> dict[str, float]:
    out: dict[str, float] = {}
    for c in (snap or {}).get("contracts", []):
        if c.get("price"):
            out[c["code"]] = c["price"]
            out[c["krx"]] = c["price"]
    return out


def book_row(view: dict[str, Any]) -> dict[str, Any]:
    pct = view.get("pnl_on_margin_pct")
    return {
        "id": view["id"],
        "contract_code": view["contract_code"],
        "side": str(view["side"]).upper(),
        "qty": view["qty"],
        "entry_price": view["entry_price"],
        "mark_price": view.get("mark_price"),
        "unrealized_pnl": view.get("unrealized_pnl"),
        "initial_margin": view.get("initial_margin"),
        "pnl_on_margin": None if pct is None else round(pct / 100, 6),
        "days_to_expiry": view.get("days_to_expiry"),
        "roll_warning": bool(view.get("roll_warning")),
        "purpose": view.get("purpose"),
    }


def basis_out(st: Any) -> dict[str, Any] | None:
    if st is None:
        return None
    return {
        "current": st.current,
        "samples": st.samples,
        "median": st.median,
        "p10": st.p10,
        "p90": st.p90,
        # market.basis_stats returns a percent (83.3); v2 uses fractions
        "percentile_of_current": (
            None if st.percentile_of_current is None else round(st.percentile_of_current / 100, 4)
        ),
    }


class DerivativesScreenQuery:
    def __init__(
        self,
        session_factory: Callable[[], Any],
        quote_service: Any,
        deriv_service: Any,
        stats_service: Any | None = None,
    ) -> None:
        self._sessions = session_factory
        self._quotes = quote_service
        self._deriv = deriv_service
        self._stats = stats_service

    async def _stories(self, report: Any, basis: dict[str, Any] | None) -> list[dict[str, Any]]:
        b = None
        if basis and basis["current"] is not None and basis["percentile_of_current"] is not None:
            b = BasisInput(
                current=basis["current"],
                percentile=basis["percentile_of_current"],
                samples=basis["samples"],
            )
        return await StoryLoader(self._stats).stories(
            "VN30",
            report,
            held=False,
            pnl=None,
            typical_drawdown=None,
            position_value=None,
            chases=[],
            subject="VN30",
            basis=b,
        )

    async def _book(self, user_id: str) -> tuple[Any, list[Any]]:
        from src.portfolio.derivative_service import DerivativePositionService  # noqa: PLC0415

        async with self._sessions() as session:
            dps = DerivativePositionService(session)
            return dps, await dps.list(user_id, include_closed=False)

    async def _stock_positions(self, user_id: str) -> list[Any]:
        from src.portfolio.repository import PortfolioRepository  # noqa: PLC0415

        async with self._sessions() as session:
            return await PortfolioRepository(session).list_open_positions(user_id)

    async def run(self, user_id: str, today: date) -> tuple[dict[str, Any], list[str]]:
        names = ("contracts", "basis", "vn30", "book", "stocks")
        results = await asyncio.gather(
            self._deriv.contracts(today),
            self._deriv.basis_history(today, days=730),
            self._deriv.vn30_baserate(),
            self._book(user_id),
            self._stock_positions(user_id),
            return_exceptions=True,
        )
        ok: dict[str, Any] = {}
        failed: list[str] = []
        for name, res in zip(names, results, strict=True):
            if isinstance(res, BaseException):
                logger.warning(
                    "readmodel.derivatives_screen.panel_failed",
                    panel=name,
                    error_type=type(res).__name__,
                )
                failed.append(name)
                ok[name] = None
            else:
                ok[name] = res
        partial = [n for n in failed if n != "stocks"]
        snap = ok["contracts"]

        book: list[dict[str, Any]] = []
        if ok["book"] is not None:
            dps, positions = ok["book"]
            marks = marks_from(snap)
            book = [book_row(dps.view(p, marks.get(p.contract_code), today)) for p in positions]

        hedge = None
        if snap is not None and ok["stocks"]:
            try:
                hedge = await hedge_view(ok["stocks"], self._quotes, self._deriv, snap)
            except Exception as exc:  # noqa: BLE001 — optional panel
                logger.warning(
                    "readmodel.derivatives_screen.hedge_failed", error_type=type(exc).__name__
                )
                partial.append("hedge")
        elif "stocks" in failed:
            partial.append("hedge")

        basis = basis_out(ok["basis"])
        stories: list[dict[str, Any]] = []
        # Failed precedents would wrongly read "no history": no stories then.
        if self._stats is not None and "vn30" not in failed:
            try:
                stories = await asyncio.wait_for(self._stories(ok["vn30"], basis), STORIES_BUDGET_S)
            except Exception as exc:  # noqa: BLE001 — optional panel, never fails the screen
                logger.warning(
                    "readmodel.derivatives_screen.panel_failed",
                    panel="stories",
                    error_type=type(exc).__name__,
                )
                partial.append("stories")

        data = {
            "vn30": snap["vn30"] if snap else None,
            "contracts": [
                {
                    "series": c["series"],
                    "code": c["code"],
                    "expiry": c["expiry"],
                    "days_to_expiry": c["days_to_expiry"],
                    "price": c.get("price"),
                    "basis": c.get("basis"),
                }
                for c in (snap or {}).get("contracts", [])
            ],
            "basis": basis,
            "vn30_evidence": evidence_out(ok["vn30"]),
            "book": book,
            "book_unrealized_pnl": sum(r["unrealized_pnl"] or 0 for r in book),
            "book_margin": sum(r["initial_margin"] or 0 for r in book),
            "hedge": hedge,
            "stories": stories,
        }
        return data, partial
