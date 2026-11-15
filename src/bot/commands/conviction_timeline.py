"""ConvictionTimelineCog — /conviction <ticker> slash command.

Owner: bot segment.
Pure adapter: reads from ThesisTimelineService, formats via conviction_timeline_embeds.
No domain logic. No direct DB writes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands

from src.bot.commands.base import BaseCog
from src.bot.commands.conviction_timeline_embeds import (
    build_conviction_embed,
    build_conviction_not_found_embed,
)
from src.platform.logging import get_logger

if TYPE_CHECKING:
    from src.readmodel.schemas import ConvictionTimelineResponse

logger = get_logger(__name__)


class ConvictionTimelineCog(BaseCog, name="conviction"):
    """Slash command: /conviction <ticker> [limit]"""

    @app_commands.command(
        name="conviction",
        description="Xem Conviction Score Timeline của một thesis theo mã cổ phiếu",
    )
    @app_commands.describe(
        ticker="Mã cổ phiếu (vd: VCB, VNM, HPG)",
        limit="Số snapshot tối đa hiển thị (mặc định 20)",
    )
    async def conviction(
        self,
        interaction: discord.Interaction,
        ticker: str,
        limit: app_commands.Range[int, 5, 50] = 20,
    ) -> None:
        await interaction.response.defer(thinking=True)

        ticker_upper = ticker.upper().strip()
        logger.info("conviction.command.called", ticker=ticker_upper, limit=limit)

        try:
            result, thesis_id = await self._fetch_timeline(
                ticker_upper, limit, user_id=self.user_id(interaction)
            )
        except Exception:
            logger.exception("conviction.command.error", ticker=ticker_upper)
            await interaction.followup.send(
                "❌ Có lỗi khi lấy dữ liệu conviction. Vui lòng thử lại sau.",
                ephemeral=True,
            )
            return

        if result is None or result.total == 0:
            embed = build_conviction_not_found_embed(ticker_upper, thesis_id=thesis_id)
        else:
            embed = build_conviction_embed(result)

        await interaction.followup.send(embed=embed)

    async def _fetch_timeline(
        self, ticker: str, limit: int, *, user_id: str
    ) -> tuple[ConvictionTimelineResponse | None, int | None]:
        """Query ThesisTimelineService via BaseCog.db_session().

        Returns (ConvictionTimelineResponse | None, thesis_id | None).
        - (None, None)        → no ACTIVE thesis found for ticker
        - (timeline, id)      → thesis found; timeline may have total == 0
        """
        from src.readmodel.timeline_service import ThesisTimelineService
        from src.thesis.repository import ThesisRepository

        async with self.db_session() as session:
            thesis = await ThesisRepository(session).latest_active_by_ticker(
                ticker, user_id=user_id
            )

            if thesis is None:
                logger.info("conviction.no_active_thesis", ticker=ticker)
                return None, None

            svc = ThesisTimelineService(session)
            timeline = await svc.get_conviction_timeline(thesis.id, limit=limit)
            return timeline, thesis.id
