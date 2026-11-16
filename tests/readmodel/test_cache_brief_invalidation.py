"""D-27 — a new brief or brief feedback evicts every phase of brief_latest for the user."""

from __future__ import annotations

from src.readmodel.cache import DashboardTTLCache


def test_invalidate_all_extras_drops_every_phase_for_that_user_only() -> None:
    c = DashboardTTLCache()
    c.set("brief_latest", "u", {"x": 1}, extra="morning")
    c.set("brief_latest", "u", {"x": 2}, extra="eod")
    c.set("brief_latest", "other", {"x": 3}, extra="morning")
    assert c.invalidate_all_extras("brief_latest", "u") == 2
    assert c.get("brief_latest", "u", extra="morning") is None
    assert c.get("brief_latest", "u", extra="eod") is None
    assert c.get("brief_latest", "other", extra="morning") == {"x": 3}
