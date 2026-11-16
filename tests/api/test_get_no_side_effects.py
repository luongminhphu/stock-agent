"""A-01 / A-25 — GET routes never scan the watchlist or call the AI."""

from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.mark.asyncio
async def test_scan_latest_without_snapshot_returns_null_and_does_not_scan(bootstrapped_client):
    with patch("src.watchlist.scan_service.ScanService.scan_user") as scan:
        res = await bootstrapped_client.get("/api/v1/readmodel/dashboard/scan/latest")
    assert res.status_code == 200
    assert res.json() is None
    scan.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["morning", "eod"])
async def test_get_brief_phase_no_longer_generates(bootstrapped_client, phase):
    res = await bootstrapped_client.get(f"/api/v1/briefing/{phase}")
    assert res.status_code in (404, 405)
