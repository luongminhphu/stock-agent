"""Outbox kinds owned by the thesis segment (external side effects, plan §3.2).

Owner: thesis segment. Producers write these rows with ``platform.outbox.enqueue_outbox``
inside their own transaction; the bot registers a delivery handler per kind.
No imports beyond the standard library, so adapters can import this cheaply.
"""

from __future__ import annotations

from typing import TypedDict

# Discord alert: an AI review judged the thesis broken (invalidation_score >= threshold).
THESIS_INVALIDATED_KIND = "discord.thesis_invalidated"


class ThesisInvalidatedPayload(TypedDict):
    thesis_id: str
    review_id: int | None
    symbol: str
    trigger_description: str
    invalidation_score: float
