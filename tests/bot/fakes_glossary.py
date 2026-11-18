"""In-memory ``GlossaryPort`` for bot tests (seed index, explain level in a dict)."""

from __future__ import annotations

from src.glossary.service import DEFAULT_LEVEL, seed_index
from src.glossary.terms import LEVELS, GlossaryIndex, Level


class FakeGlossary:
    def __init__(self, level: Level = DEFAULT_LEVEL, *, fail: bool = False) -> None:
        self.levels: dict[str, Level] = {}
        self.default = level
        self.fail = fail
        self.set_calls: list[tuple[str, Level]] = []

    async def index(self) -> GlossaryIndex:
        if self.fail:
            raise RuntimeError("secret-db-password")
        return seed_index()

    async def get_level(self, user_id: str) -> Level:
        if self.fail:
            raise RuntimeError("secret-db-password")
        return self.levels.get(user_id, self.default)

    async def set_level(self, user_id: str, level: Level) -> Level:
        if self.fail:
            raise RuntimeError("secret-db-password")
        assert level in LEVELS
        self.set_calls.append((user_id, level))
        self.levels[user_id] = level
        return level
