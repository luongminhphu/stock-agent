"""SEC-15: bot messages never ping @everyone / roles / users."""

from __future__ import annotations

from src.bot.app import create_bot


async def test_bot_suppresses_all_mentions() -> None:
    bot = create_bot()
    try:
        am = bot.allowed_mentions
        assert am is not None
        assert am.everyone is False
        assert am.roles is False
        assert am.users is False
        assert am.replied_user is False
    finally:
        await bot.close()
