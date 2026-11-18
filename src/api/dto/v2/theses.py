"""v2 DTOs for thesis writes (/api/v2/theses/*).

Owner: api segment. Validation of the rules themselves belongs to
``thesis.ThesisService.set_invalidation_rules`` (``InvalidRuleError`` -> 422).
"""

from __future__ import annotations

from typing import Any

from pydantic import Field

from src.api.dto.v2 import RequestModel
from src.api.dto.v2.screens import StoredRuleOut, _Out

# Transport cap only; the domain limit (10 rules) answers with its own Vietnamese message.
MAX_RULES_BODY = 50


class InvalidationRulesIn(RequestModel):
    """``{"rules": [{"label": "...", "condition": {"type": "...", ...}}]}``; [] clears."""

    rules: list[dict[str, Any] | str] = Field(max_length=MAX_RULES_BODY)


class InvalidationRulesOut(_Out):
    thesis_id: int
    ticker: str
    rules: list[StoredRuleOut]
