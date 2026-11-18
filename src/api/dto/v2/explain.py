"""v2 explain DTOs (``POST /api/v2/explain``: "Con số này nghĩa là gì?").

Owner: api segment. ``numbers`` is untrusted client data: an object whose compact JSON is at
most ``NUMBERS_JSON_MAX`` bytes (422 otherwise); the request body as a whole is capped at
``EXPLAIN_BODY_MAX`` bytes (413).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from src.ai.agents.explain_numbers import KIND_MAX, NUMBERS_JSON_MAX, numbers_json
from src.api.dto.v2 import RequestModel
from src.api.dto.v2.glossary import LevelValue

EXPLAIN_LABEL = "AI diễn giải số liệu"
EXPLAIN_BODY_MAX = NUMBERS_JSON_MAX + 1024


class ExplainIn(RequestModel):
    kind: str = Field(min_length=1, max_length=KIND_MAX, pattern=r"^[A-Za-z0-9_\-]+$")
    numbers: dict[str, Any]
    level: LevelValue | None = None  # default: the owner's saved explain level

    @field_validator("numbers")
    @classmethod
    def _size_cap(cls, v: dict[str, Any]) -> dict[str, Any]:
        if not v:
            raise ValueError("numbers must not be empty")
        if len(numbers_json(v).encode()) > NUMBERS_JSON_MAX:
            raise ValueError(f"numbers larger than {NUMBERS_JSON_MAX} bytes")
        return v


class ExplainOut(BaseModel):
    text: str | None
    source: Literal["ai", "none"]
    label: str = EXPLAIN_LABEL
