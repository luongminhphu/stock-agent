"""Statistics commands cog (step 2, PR 2D).

Owner: bot segment. Adapter only: validate the input, call ``market.stats_service.StatsService``
(through ``platform.bootstrap.get_stats_service``), send the embed built by
``stats_embeds.build_stats_embed`` with the glossary terms footer and the "📖 Giải thích"
button (``bot.glossary_ui``, PR 3D). No statistics are computed here.

Commands (owner-only through ``OwnerOnlyTree``):
    /baserate <ticker> [dieu_kien] [khung]   Base rate after a preset condition
    /drawdown <ticker>                       current Drawdown vs history, recoveries
    /valuation <ticker>                      P/E percentile vs own history and Sector peers
    /volregime <ticker>                      Volatility regime and what followed
    /liquidity <ticker> [gia_tri_vi_the]     ADTV, sessions to exit a Position
    /event <ticker> <loai>                   returns after Quarterly earnings / ex-dates
    /seasonality <ticker>                    months and weekdays (Benjamini–Hochberg)
    /breadth                                 Market breadth of the VN30 basket
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from src.bot.commands.base import BaseCog
from src.bot.commands.stats_embeds import build_stats_embed, build_stats_error_embed
from src.bot.glossary_ui import GlossaryGateway, GlossaryPort, annotate_embeds, send_with_explain
from src.platform.bootstrap import get_stats_service
from src.platform.logging import get_logger
from src.stats.common import Unavailable
from src.stats.conditions import (
    Always,
    Condition,
    DrawdownFromHigh,
    PriceVsMA,
    RsiBand,
    VolumeRatio,
)

logger = get_logger(__name__)

TICKER_RE = re.compile(r"^[A-Z0-9]{3,10}$")
INVALID_TICKER = "Ticker không hợp lệ (3–10 chữ in hoa hoặc số, ví dụ FPT)."

# Preset conditions offered by /baserate (value -> (choice label, condition)). "none" is the
# Base rate of every session (stats.conditions.Always).
CONDITION_PRESETS: dict[str, tuple[str, Condition]] = {
    "none": ("Không điều kiện (mọi phiên)", Always()),
    "dd20": (
        "Giảm ≥20% từ đỉnh 250 phiên",
        DrawdownFromHigh(window=250, op="lte", threshold=-0.2),
    ),
    "above_ma200": ("Giá Close trên MA200", PriceVsMA(window=200, side="above")),
    "below_ma50": ("Giá Close dưới MA50", PriceVsMA(window=50, side="below")),
    "volume_2x": ("Khối lượng ≥2× TB20", VolumeRatio(window=20, op="gte", threshold=2.0)),
    "rsi_lt30": ("RSI < 30", RsiBand(window=14, low=0.0, high=30.0)),
    "rsi_gt70": ("RSI > 70", RsiBand(window=14, low=70.0, high=100.0)),
}
DEFAULT_PRESET = "none"

# /baserate horizon choices (sessions); the engine computes all of them, the summary uses one.
HORIZON_LABELS: dict[int, str] = {
    5: "1 tuần (5 phiên)",
    20: "1 tháng (20 phiên)",
    60: "3 tháng (60 phiên)",
    250: "1 năm (250 phiên)",
}
DEFAULT_HORIZON = 20

EVENT_LABELS: dict[str, str] = {
    "earnings": "Quarterly earnings (ngày công bố ước tính)",
    "ex_date": "Ngày GDKHQ (Corporate action)",
}

MAX_POSITION_VALUE = 1e13  # VND; anything larger is a typo

_CONDITION_CHOICES = [
    app_commands.Choice(name=label, value=key) for key, (label, _) in CONDITION_PRESETS.items()
]
_HORIZON_CHOICES = [app_commands.Choice(name=label, value=h) for h, label in HORIZON_LABELS.items()]
_EVENT_CHOICES = [app_commands.Choice(name=label, value=k) for k, label in EVENT_LABELS.items()]


def normalize_ticker(raw: str) -> str | None:
    """``" hpg "`` -> ``"HPG"``; None when it is not a ticker."""
    t = (raw or "").strip().upper()
    return t if TICKER_RE.fullmatch(t) else None


def _choice_value[T: (str, int, float)](choice: app_commands.Choice[T] | T | None, default: T) -> T:
    if choice is None:
        return default
    if isinstance(choice, app_commands.Choice):
        return choice.value
    return choice


class StatsCog(BaseCog):
    """Slash commands over ``StatsService``; ``stats_service`` and ``glossary`` are injectable
    for tests."""

    def __init__(
        self,
        bot: commands.Bot,
        stats_service: Any | None = None,
        glossary: GlossaryPort | None = None,
    ) -> None:
        super().__init__(bot)
        self._stats_service = stats_service
        self._glossary: GlossaryPort = glossary or GlossaryGateway()

    def _service(self) -> Any:
        return self._stats_service if self._stats_service is not None else get_stats_service()

    async def _respond(
        self,
        interaction: discord.Interaction,
        title: str,
        call: Callable[[Any], Awaitable[Any]],
        *,
        command: str,
        subject: str,
        summary: Callable[[Any], str] | None = None,
        context: list[tuple[str, str]] | None = None,
    ) -> None:
        """Defer, call the service, send one embed (a generic error embed on failure)."""
        await self.defer(interaction, ephemeral=False)
        try:
            result = await call(self._service())
            text = None
            if summary is not None and not isinstance(result, Unavailable):
                text = summary(result)
            embed = build_stats_embed(title, result, summary=text, context=context or [])
        except Exception as exc:  # noqa: BLE001 — the user gets a generic message, never exc text
            logger.error(
                "bot.stats.failed",
                command=command,
                subject=subject,
                error_type=type(exc).__name__,
                exc_info=exc,
            )
            await interaction.followup.send(embed=build_stats_error_embed(title))
            return
        keys = annotate_embeds([embed], await self._glossary.index())
        await send_with_explain(interaction, embed, keys, self._glossary)

    async def _ticker_or_reject(self, interaction: discord.Interaction, raw: str) -> str | None:
        ticker = normalize_ticker(raw)
        if ticker is None:
            await self.defer(interaction)
            await self.send_error(
                interaction, title="Ticker không hợp lệ", description=INVALID_TICKER
            )
        return ticker

    # ── /baserate ──────────────────────────────────────────────────────────

    @app_commands.command(
        name="baserate", description="Base rate: điều gì đã xảy ra sau một điều kiện"
    )
    @app_commands.describe(
        ticker="Ticker, VD: HPG",
        dieu_kien="Điều kiện (mặc định: không điều kiện)",
        khung="Khung thời gian cho câu tóm tắt (mặc định: 1 tháng)",
    )
    @app_commands.choices(dieu_kien=_CONDITION_CHOICES)
    @app_commands.choices(khung=_HORIZON_CHOICES)
    async def baserate(
        self,
        interaction: discord.Interaction,
        ticker: str,
        dieu_kien: app_commands.Choice[str] | None = None,
        khung: app_commands.Choice[int] | None = None,
    ) -> None:
        t = await self._ticker_or_reject(interaction, ticker)
        if t is None:
            return
        key = _choice_value(dieu_kien, DEFAULT_PRESET)
        label, condition = CONDITION_PRESETS.get(key, CONDITION_PRESETS[DEFAULT_PRESET])
        horizon = _choice_value(khung, DEFAULT_HORIZON)
        if horizon not in HORIZON_LABELS:
            horizon = DEFAULT_HORIZON
        await self._respond(
            interaction,
            f"Base rate · {t}",
            lambda s: s.baserate(t, condition),
            command="baserate",
            subject=t,
            summary=lambda r: r.plain_summary(horizon),
            context=[("Điều kiện", label), ("Khung tóm tắt", HORIZON_LABELS[horizon])],
        )

    # ── single-ticker analyses ─────────────────────────────────────────────

    @app_commands.command(name="drawdown", description="Drawdown hiện tại so với lịch sử")
    @app_commands.describe(ticker="Ticker, VD: HPG")
    async def drawdown(self, interaction: discord.Interaction, ticker: str) -> None:
        t = await self._ticker_or_reject(interaction, ticker)
        if t is None:
            return
        await self._respond(
            interaction,
            f"Drawdown · {t}",
            lambda s: s.drawdown(t),
            command="drawdown",
            subject=t,
        )

    @app_commands.command(name="valuation", description="P/E so với lịch sử và cùng Sector")
    @app_commands.describe(ticker="Ticker, VD: HPG")
    async def valuation(self, interaction: discord.Interaction, ticker: str) -> None:
        t = await self._ticker_or_reject(interaction, ticker)
        if t is None:
            return
        await self._respond(
            interaction,
            f"Định giá · {t}",
            lambda s: s.valuation(t),
            command="valuation",
            subject=t,
        )

    @app_commands.command(name="volregime", description="Mức Volatility hiện tại và tiền lệ")
    @app_commands.describe(ticker="Ticker, VD: HPG")
    async def volregime(self, interaction: discord.Interaction, ticker: str) -> None:
        t = await self._ticker_or_reject(interaction, ticker)
        if t is None:
            return
        await self._respond(
            interaction,
            f"Volatility · {t}",
            lambda s: s.vol_regime(t),
            command="volregime",
            subject=t,
        )

    @app_commands.command(
        name="liquidity", description="Liquidity: ADTV và số phiên để thoát vị thế"
    )
    @app_commands.describe(
        ticker="Ticker, VD: HPG",
        gia_tri_vi_the="Giá trị Position cần thoát (đồng), tuỳ chọn",
    )
    async def liquidity(
        self,
        interaction: discord.Interaction,
        ticker: str,
        gia_tri_vi_the: app_commands.Range[float, 1.0, MAX_POSITION_VALUE] | None = None,
    ) -> None:
        t = await self._ticker_or_reject(interaction, ticker)
        if t is None:
            return
        value = float(gia_tri_vi_the) if gia_tri_vi_the is not None else None
        await self._respond(
            interaction,
            f"Liquidity · {t}",
            lambda s: s.liquidity(t, value),
            command="liquidity",
            subject=t,
        )

    @app_commands.command(name="event", description="Diễn biến giá sau sự kiện (Base rate)")
    @app_commands.describe(ticker="Ticker, VD: HPG", loai="Loại sự kiện")
    @app_commands.choices(loai=_EVENT_CHOICES)
    async def event(
        self,
        interaction: discord.Interaction,
        ticker: str,
        loai: app_commands.Choice[str],
    ) -> None:
        t = await self._ticker_or_reject(interaction, ticker)
        if t is None:
            return
        kind = _choice_value(loai, "earnings")
        if kind not in EVENT_LABELS:
            kind = "earnings"
        await self._respond(
            interaction,
            f"Sự kiện · {t}",
            lambda s: s.event_study(t, kind),
            command="event",
            subject=t,
            context=[("Loại sự kiện", EVENT_LABELS[kind])],
        )

    @app_commands.command(name="seasonality", description="Tháng và thứ trong tuần (có hiệu chỉnh)")
    @app_commands.describe(ticker="Ticker, VD: HPG")
    async def seasonality(self, interaction: discord.Interaction, ticker: str) -> None:
        t = await self._ticker_or_reject(interaction, ticker)
        if t is None:
            return
        await self._respond(
            interaction,
            f"Tính mùa vụ · {t}",
            lambda s: s.seasonality(t),
            command="seasonality",
            subject=t,
        )

    # ── basket ─────────────────────────────────────────────────────────────

    @app_commands.command(name="breadth", description="Độ rộng Market của rổ VN30")
    async def breadth(self, interaction: discord.Interaction) -> None:
        await self._respond(
            interaction,
            "Độ rộng Market · VN30",
            lambda s: s.breadth(),
            command="breadth",
            subject="VN30",
        )


__all__ = [
    "CONDITION_PRESETS",
    "EVENT_LABELS",
    "HORIZON_LABELS",
    "StatsCog",
    "normalize_ticker",
]
