"""market.jobs.run_eod_close_capture — one retry on adapter error, then raise."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.market import jobs


def _result(error: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        error=error,
        session_date="2026-11-12",
        requested=1,
        captured=0 if error else 1,
        no_match=0,
        pending=[],
        from_candle=1,
        flagged=0,
    )


async def test_retries_once_then_returns(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    calls: list[list[str]] = []
    results = [_result("timeout"), _result()]

    async def fake_capture(tickers: list[str]) -> SimpleNamespace:
        calls.append(tickers)
        return results.pop(0)

    monkeypatch.setattr(jobs, "capture_eod_close", fake_capture)
    monkeypatch.setattr(jobs, "EOD_CLOSE_RETRY_SECS", 0)
    out = await jobs.run_eod_close_capture(["FPT"])
    assert out.error is None and calls == [["FPT"], ["FPT"]]


async def test_raises_when_retry_fails(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    async def fake_capture(tickers: list[str]) -> SimpleNamespace:
        return _result("down")

    monkeypatch.setattr(jobs, "capture_eod_close", fake_capture)
    monkeypatch.setattr(jobs, "EOD_CLOSE_RETRY_SECS", 0)
    with pytest.raises(RuntimeError, match="down"):
        await jobs.run_eod_close_capture(["FPT"])
