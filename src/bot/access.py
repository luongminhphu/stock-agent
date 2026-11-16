"""Owner-only access for the Discord adapter (single-user mode).

Owner: bot segment. Every slash command, component interaction and reaction
handler must pass ``is_owner`` — otherwise any guild member could run commands
(spending the AI budget) or record buy/sell signals by reacting to bot messages.
"""

from __future__ import annotations

import discord
from discord import app_commands

from src.platform.config import settings
from src.platform.logging import get_logger

logger = get_logger(__name__)

DENIED_MESSAGE = "Bot này chỉ phục vụ chủ sở hữu Portfolio."


def is_owner(user_id: int | str | None) -> bool:
    """True when ``user_id`` is OWNER_USER_ID.

    Deny by default: when OWNER_USER_ID is not configured nobody passes, so a
    misconfigured bot is inert instead of open to every guild member. Bot
    startup logs ``bot.access.owner_not_configured`` once.
    """
    owner = settings.owner_user_id.strip()
    if not owner:
        return False
    return user_id is not None and str(user_id) == owner


async def deny(interaction: discord.Interaction) -> None:
    logger.warning(
        "bot.access.denied",
        user_id=str(interaction.user.id),
        command=getattr(interaction.command, "qualified_name", None),
    )
    try:
        if interaction.response.is_done():
            await interaction.followup.send(DENIED_MESSAGE, ephemeral=True)
        else:
            await interaction.response.send_message(DENIED_MESSAGE, ephemeral=True)
    except discord.HTTPException:
        pass


class OwnerOnlyTree(app_commands.CommandTree):
    """Global check: slash commands run only for OWNER_USER_ID."""

    async def interaction_check(self, interaction: discord.Interaction, /) -> bool:
        if is_owner(interaction.user.id):
            return True
        await deny(interaction)
        return False


class OwnerOnlyView(discord.ui.View):
    """Base view whose buttons/selects respond only to the owner."""

    async def interaction_check(self, interaction: discord.Interaction, /) -> bool:
        if is_owner(interaction.user.id):
            return True
        await deny(interaction)
        return False
