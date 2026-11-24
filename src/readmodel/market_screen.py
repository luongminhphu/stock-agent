"""MarketScreenQuery — one read for the /app "Thị trường" screen (GET /api/v2/screens/market).

Owner: readmodel. Read-only; no AI. RRG is heavy and loads lazily from its own route.

Panels (concurrent; failures → ``partial``, never exception text):
  indices    — index quotes (same source as the shell strip)
  mood       — latest watchlist scan: market bias and share of green tickers
  heatmap    — today's change of every ticker the user follows (holdings, watchlist,
               plans), grouped by sector; ratios as fractions
  catalysts  — pending catalysts of active plans, dated first
  stories    — VN-Index precedent stories (readmodel.stories_query), only with injected
               ``baserate_service`` and ``stats_service``; otherwise ``[]``
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from typing import Any

from src.platform.logging import get_logger
from src.readmodel.shell_query import market_strip
from src.readmodel.stories_query import StoryLoader

logger = get_logger(__name__)

# Optional stories step: a slow fundamentals source must not hold up the screen.
STORIES_BUDGET_S = 6.0

PANELS = ("indices", "mood", "heatmap", "catalysts", "stories")
MARKET_SYMBOL = "VNINDEX"
CATALYST_LIMIT = 20


def heatmap_groups(quotes: Iterable[Any], sector_of: Callable[[str], str]) -> list[dict[str, Any]]:
    """Pure: quotes → sectors (worst average change first) → tickers (worst first)."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for q in quotes:
        if not q.price:
            continue
        t = q.ticker.upper()
        groups.setdefault(sector_of(t), []).append(
            {
                "ticker": t,
                "price": float(q.price),
                "change_ratio": round(float(q.change_pct) / 100, 6),
                "ceiling": bool(q.ceiling and q.price >= q.ceiling),
                "floor": bool(q.floor and q.price <= q.floor),
            }
        )
    out = []
    for sector, cells in groups.items():
        cells.sort(key=lambda c: (c["change_ratio"], c["ticker"]))
        avg = sum(c["change_ratio"] for c in cells) / len(cells)
        out.append({"sector": sector, "avg_change": round(avg, 6), "cells": cells})
    out.sort(key=lambda g: (g["avg_change"], g["sector"]))
    return out


def mood_out(scan: dict[str, Any] | None) -> dict[str, Any] | None:
    if not scan:
        return None
    green = scan.get("green_pct")
    try:
        green_ratio = None if green is None else round(float(green) / 100, 4)
    except (TypeError, ValueError):
        green_ratio = None
    bias = scan.get("market_bias") or scan.get("bias")
    return {
        "bias": str(bias) if bias else None,
        "green_ratio": green_ratio,
        "scanned_at": scan.get("scanned_at"),
    }


def catalysts_out(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "id": r.get("id"),
            "ticker": str(r.get("ticker") or r.get("thesis_ticker") or "").upper(),
            "description": str(r.get("description") or ""),
            # ISO date or datetime string from the thesis query → plain date part
            "expected_date": (str(r["expected_date"])[:10] if r.get("expected_date") else None),
            "days_until": r.get("days_until"),
        }
        for r in rows[:CATALYST_LIMIT]
    ]


class MarketScreenQuery:
    def __init__(
        self,
        session_factory: Callable[[], Any],
        quote_service: Any,
        registry: Any,
        *,
        baserate_service: Any | None = None,
        stats_service: Any | None = None,
    ) -> None:
        self._sessions = session_factory
        self._quotes = quote_service
        self._registry = registry
        self._baserate = baserate_service
        self._stats = stats_service

    def _sector(self, ticker: str) -> str:
        info = self._registry.get(ticker)
        sector = getattr(info, "sector", None)
        return str(getattr(sector, "value", sector) or "Other")

    async def _indices(self) -> Any:
        return await market_strip(self._quotes)

    async def _mood(self, user_id: str) -> Any:
        from src.readmodel.dashboard_service import DashboardService  # noqa: PLC0415

        async with self._sessions() as session:
            return await DashboardService(session).get_scan_latest(user_id)

    async def _heatmap(self) -> list[dict[str, Any]]:
        from src.readmodel.universe_query import known_tickers  # noqa: PLC0415

        async with self._sessions() as session:
            tickers = sorted(await known_tickers(session))
        if not tickers:
            return []
        quotes = await self._quotes.get_bulk_quotes(tickers)
        return heatmap_groups(quotes, self._sector)

    async def _catalysts(self, user_id: str) -> Any:
        from src.readmodel.dashboard_service import DashboardService  # noqa: PLC0415

        async with self._sessions() as session:
            return await DashboardService(session).get_upcoming_catalysts(user_id)

    async def _stories(self) -> list[dict[str, Any]]:
        if self._baserate is None or self._stats is None:
            return []
        # A failed report raises here, so a missing history never reads "no precedents".
        report = await self._baserate.analyze(MARKET_SYMBOL)
        return await StoryLoader(self._stats).stories(
            MARKET_SYMBOL,
            report,
            held=False,
            pnl=None,
            typical_drawdown=None,
            position_value=None,
            chases=[],
            subject="VN-Index",
        )

    async def run(self, user_id: str) -> tuple[dict[str, Any], list[str]]:
        results = await asyncio.gather(
            self._indices(),
            self._mood(user_id),
            self._heatmap(),
            self._catalysts(user_id),
            asyncio.wait_for(self._stories(), STORIES_BUDGET_S),
            return_exceptions=True,
        )
        partial: list[str] = []
        ok: dict[str, Any] = {}
        for name, res in zip(PANELS, results, strict=True):
            if isinstance(res, BaseException):
                logger.warning(
                    "readmodel.market_screen.panel_failed",
                    panel=name,
                    error_type=type(res).__name__,
                )
                partial.append(name)
                ok[name] = None
            else:
                ok[name] = res
        indices = ok["indices"] or []
        data = {
            "indices": [vars(i) for i in indices],
            "mood": mood_out(ok["mood"]),
            "heatmap": ok["heatmap"] or [],
            "catalysts": catalysts_out(ok["catalysts"] or []),
            "stories": ok["stories"] or [],
        }
        return data, partial
