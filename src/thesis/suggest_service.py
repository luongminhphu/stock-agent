"""SuggestService — AI draft thesis for a ticker, with VN market context resolved first.

Owner: thesis segment. Moved from ``api/routes/thesis.py`` (audit A-15): the route
used to resolve the symbol registry and write the prompt context line itself.

Nothing is persisted: the result is a draft the investor reviews before saving.
Agent errors (``AIError`` / ``ValueError`` for an unparseable answer) propagate to
the adapter, which maps them to HTTP / Discord messages.
"""

from __future__ import annotations

from typing import Any

from src.ai.schemas import ThesisSuggestionResult


class SuggestService:
    """Resolve company name / sector / key metrics, then ask the suggest agent."""

    def __init__(self, agent: Any, symbol_registry: Any) -> None:
        self._agent = agent
        self._registry = symbol_registry

    def market_context(self, ticker: str) -> tuple[str, str, str]:
        """(company_name, sector, extra_context); empty strings for an unknown ticker."""
        from src.market.registry import SymbolNotFoundError  # noqa: PLC0415

        try:
            info = self._registry.resolve(ticker)
        except SymbolNotFoundError:
            # Unknown to the registry: the model infers the context on its own.
            return "", "", ""
        extra = f"Key metrics cần theo dõi: {info.key_metrics}" if info.key_metrics else ""
        return info.name, info.sector.value, extra

    async def suggest(self, ticker: str) -> ThesisSuggestionResult:
        company_name, sector, extra_context = self.market_context(ticker)
        result: ThesisSuggestionResult = await self._agent.suggest(
            ticker=ticker,
            company_name=company_name,
            sector=sector,
            extra_context=extra_context,
        )
        return result
