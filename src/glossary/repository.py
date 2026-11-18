"""Glossary repository — async DB access for suggestions and user settings.

Owner: glossary segment. Only ``glossary.service`` calls this (api/bot go through the service,
contract ``adapters-no-repository``).
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.glossary.models import GlossarySuggestion, UserSetting

LIST_LIMIT_MAX = 100


class GlossaryRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_suggestion(self, row: GlossarySuggestion) -> GlossarySuggestion:
        self._session.add(row)
        await self._session.flush()
        return row

    async def get_suggestion(self, suggestion_id: int) -> GlossarySuggestion | None:
        return await self._session.get(GlossarySuggestion, suggestion_id)

    async def list_suggestions(
        self, status: str | None, limit: int = LIST_LIMIT_MAX
    ) -> list[GlossarySuggestion]:
        stmt = select(GlossarySuggestion)
        if status is not None:
            stmt = stmt.where(GlossarySuggestion.status == status)
        stmt = stmt.order_by(GlossarySuggestion.created_at.desc(), GlossarySuggestion.id.desc())
        rows = await self._session.scalars(stmt.limit(min(limit, LIST_LIMIT_MAX)))
        return list(rows)

    async def open_suggestion_with_key(
        self, key: str, *, exclude_id: int | None = None
    ) -> GlossarySuggestion | None:
        """A pending or approved suggestion for ``key`` (rejected ones may be proposed again)."""
        stmt = select(GlossarySuggestion).where(
            GlossarySuggestion.key == key,
            GlossarySuggestion.status.in_(("pending", "approved")),
        )
        if exclude_id is not None:
            stmt = stmt.where(GlossarySuggestion.id != exclude_id)
        return (await self._session.scalars(stmt.limit(1))).first()

    async def approved_suggestions(self) -> list[GlossarySuggestion]:
        stmt = (
            select(GlossarySuggestion)
            .where(GlossarySuggestion.status == "approved")
            .order_by(GlossarySuggestion.id)
        )
        return list(await self._session.scalars(stmt))

    async def get_setting(self, user_id: str) -> UserSetting | None:
        return await self._session.get(UserSetting, user_id)

    async def put_explain_level(self, user_id: str, level: str, now: dt.datetime) -> UserSetting:
        row = await self.get_setting(user_id)
        if row is None:
            row = UserSetting(user_id=user_id, explain_level=level, updated_at=now)
            self._session.add(row)
        else:
            row.explain_level = level
            row.updated_at = now
        await self._session.flush()
        return row
