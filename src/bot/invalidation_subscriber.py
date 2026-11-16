"""
Invalidation alert delivery — bot segment.

Delivers outbox rows of kind ``thesis.notifications.THESIS_INVALIDATED_KIND`` as a Discord
embed so the owner is notified when an AI review judges a thesis broken.

Owner: bot segment (thin adapter — no domain logic).
Producer: thesis/thesis_review_listener.py writes the outbox row in the same transaction
as the review (plan §3.2), so the alert survives restarts and also reaches Discord when
the review ran in the API process. Delivery: bot.scheduler.OutboxWorker.
"""

from __future__ import annotations

from typing import Any

import discord

from src.platform.logging import get_logger
from src.platform.outbox import register_outbox_handler
from src.thesis.notifications import THESIS_INVALIDATED_KIND

logger = get_logger(__name__)

# Colour thresholds — mirror INVALIDATION_THRESHOLD in thesis_review_listener.py
_COLOR_CRITICAL = 0xE74C3C  # red    — score >= 0.90 (INVALIDATED verdict)
_COLOR_HIGH = 0xE67E22  # orange — score >= 0.75 (BEARISH verdict)
_COLOR_WARN = 0xF1C40F  # yellow — below 0.90 but still triggered

_TRIGGER_DESC_MAX = 300


class InvalidationSubscriber:
    """Outbox handler: thesis invalidated → Discord embed for owner.

    Raises when the alert cannot be sent (client not ready, channel missing, Discord
    error) so the outbox retries it with backoff instead of losing it.

    Embed structure:
        Title   : 🚨 Thesis invalidated — {SYMBOL}
        Colour  : red (≥0.90) / orange (≥0.75) / yellow (< 0.90)
        Fields  : symbol, invalidation_score, trigger_description
        Footer  : thesis_id + review_id
    """

    def __init__(self, channel_id: int) -> None:
        self._channel_id = channel_id
        self._client: discord.Client | None = None

    def set_client(self, client: discord.Client) -> None:
        self._client = client

    def register(self) -> None:
        register_outbox_handler(THESIS_INVALIDATED_KIND, self.deliver)
        logger.info("invalidation_subscriber.registered", channel_id=self._channel_id)

    async def deliver(self, payload: dict[str, Any]) -> None:
        if self._client is None:
            raise RuntimeError("discord client not ready")

        channel = self._client.get_channel(self._channel_id)
        if channel is None:
            raise RuntimeError(f"alert channel {self._channel_id} not found")

        await channel.send(embed=self._build_embed(payload))  # type: ignore[union-attr]
        logger.warning(
            "invalidation_subscriber.sent",
            symbol=payload.get("symbol"),
            thesis_id=payload.get("thesis_id"),
            invalidation_score=payload.get("invalidation_score"),
        )

    def _build_embed(self, payload: dict[str, Any]) -> discord.Embed:
        score = float(payload.get("invalidation_score") or 0.0)
        if score >= 0.90:
            colour = _COLOR_CRITICAL
        elif score >= 0.75:
            colour = _COLOR_HIGH
        else:
            colour = _COLOR_WARN

        symbol = str(payload.get("symbol") or "")
        symbol_label = symbol.upper() if symbol else "(unknown)"
        embed = discord.Embed(
            title=f"🚨 Thesis invalidated — {symbol_label}",
            colour=colour,
        )

        embed.add_field(
            name="Symbol",
            value=f"`{symbol_label}`",
            inline=True,
        )
        embed.add_field(
            name="Invalidation score",
            value=f"{score:.0%}",
            inline=True,
        )

        description = str(payload.get("trigger_description") or "").strip()
        if len(description) > _TRIGGER_DESC_MAX:
            description = description[:_TRIGGER_DESC_MAX] + "…"
        if description:
            embed.add_field(
                name="Trigger",
                value=description,
                inline=False,
            )

        embed.add_field(
            name="Next step",
            value="Review thesis with `/thesis review` or close with `/thesis close`.",
            inline=False,
        )

        embed.set_footer(
            text=f"thesis_id: {payload.get('thesis_id')}  •  review_id: {payload.get('review_id')}"
        )
        return embed
