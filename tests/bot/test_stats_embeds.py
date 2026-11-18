"""Statistics embeds: summary first, detail lines, caveats, Unavailable, Discord limits."""

from __future__ import annotations

from datetime import date

import pytest

from src.bot.commands.stats_embeds import (
    DETAIL_NAME,
    EMBED_TOTAL_LIMIT,
    FIELD_VALUE_LIMIT,
    FOOTER,
    MAX_FIELDS,
    UNAVAILABLE_PREFIX,
    WARNINGS_NAME,
    build_stats_embed,
    build_stats_error_embed,
    pack_lines,
)
from src.stats.breadth import analyze_breadth
from src.stats.common import Unavailable
from src.stats.conditions import DrawdownFromHigh
from src.stats.drawdown import analyze_drawdown
from src.stats.events import event_study
from src.stats.language import ForbiddenLanguageError, check_plain_language, count_sentences
from src.stats.liquidity import analyze_liquidity
from src.stats.returns import conditional_returns
from src.stats.seasonality import analyze_seasonality
from src.stats.valuation import analyze_valuation
from src.stats.volregime import analyze_vol_regime
from tests.stats.factories import quarterly_pe, random_frame

FRAME = random_frame(2000, seed=1, ticker="HPG")
MARKET = random_frame(2000, seed=2, ticker="VNINDEX")


def _reports() -> dict[str, object]:
    events = [d.date() for d in FRAME.data.index[100::63]]
    basket = {f"T{i}": random_frame(800, seed=i, ticker=f"T{i}") for i in range(10)}
    return {
        "baserate": conditional_returns(
            "HPG", DrawdownFromHigh(op="lte", threshold=-0.2), frames={"HPG": FRAME}
        ),
        "drawdown": analyze_drawdown(FRAME),
        "volregime": analyze_vol_regime(FRAME),
        "liquidity": analyze_liquidity(FRAME, "HOSE", position_value=5e9),
        "event": event_study(FRAME, events, market=MARKET, event_label="GDKHQ"),
        "seasonality": analyze_seasonality(FRAME),
        "breadth": analyze_breadth(basket, universe="VN30"),
        "valuation": analyze_valuation(
            "HPG", quarterly_pe(1), date(2023, 1, 1), peers={"HSG": quarterly_pe(2)}
        ),
    }


REPORTS = _reports()


def _assert_limits(embed) -> None:  # type: ignore[no-untyped-def]
    assert len(embed) <= EMBED_TOTAL_LIMIT
    assert len(embed.fields) <= MAX_FIELDS
    assert len(embed.description or "") <= 4096
    for f in embed.fields:
        assert 0 < len(f.value) <= FIELD_VALUE_LIMIT
        assert len(f.name) <= 256


@pytest.mark.parametrize("kind", list(REPORTS))
def test_summary_first_then_details_and_caveats(kind: str) -> None:
    report = REPORTS[kind]
    embed = build_stats_embed(f"{kind} · HPG", report)  # type: ignore[arg-type]

    summary = report.plain_summary()  # type: ignore[attr-defined]
    assert embed.description == summary
    assert check_plain_language(embed.description) == embed.description
    assert count_sentences(embed.description) <= 2
    assert embed.footer.text == FOOTER

    names = [f.name for f in embed.fields]
    assert names[0] == DETAIL_NAME
    details = "\n".join(f.value for f in embed.fields if f.name.startswith(DETAIL_NAME))
    for line in report.detail_lines():  # type: ignore[attr-defined]
        assert line in details
    warnings = report.warnings()  # type: ignore[attr-defined]
    if warnings:
        assert names[-1] == WARNINGS_NAME
        for w in warnings:
            assert w in embed.fields[-1].value
    else:
        assert WARNINGS_NAME not in names
    _assert_limits(embed)


def test_baserate_detail_has_n_period_quantiles_baseline_and_small_sample_warning() -> None:
    report = REPORTS["baserate"]
    embed = build_stats_embed(
        "Base rate · HPG",
        report,  # type: ignore[arg-type]
        summary=report.plain_summary(60),  # type: ignore[attr-defined]
        context=[("Điều kiện", "Giảm ≥20% từ đỉnh 250 phiên")],
    )
    assert embed.description == report.plain_summary(60)  # type: ignore[attr-defined]
    assert embed.fields[0].name == "Điều kiện"
    detail = embed.fields[1].value
    assert "P10" in detail and "P50" in detail and "P90" in detail
    assert "mọi ngày cùng giai đoạn" in detail  # baseline
    assert "dưới 30" in embed.fields[-1].value  # n < 30 caveat


def test_survivorship_caveat_on_breadth() -> None:
    embed = build_stats_embed("Độ rộng Market · VN30", REPORTS["breadth"])  # type: ignore[arg-type]
    assert "Chỉ gồm mã đang niêm yết" in embed.fields[-1].value


def test_unavailable_shows_reason_and_no_numbers() -> None:
    embed = build_stats_embed(
        "Định giá · ABC",
        Unavailable(reason="Chưa nối nguồn dữ liệu cơ bản."),
        context=[("Loại sự kiện", "Ngày GDKHQ")],
    )
    assert embed.description == f"{UNAVAILABLE_PREFIX}Chưa nối nguồn dữ liệu cơ bản."
    assert embed.description.startswith("Chưa có dữ liệu: ")
    assert [f.name for f in embed.fields] == ["Loại sự kiện"]
    assert embed.footer.text == FOOTER


class _Huge:
    def __init__(self, summary: str = "Từ 01/2010 đến 11/2026, 3/40 lần giá cao hơn.") -> None:
        self._summary = summary

    def plain_summary(self) -> str:
        return self._summary

    def detail_lines(self) -> list[str]:
        return [f"Dòng {i}: " + "x" * 400 for i in range(200)] + ["y" * 5000]

    def warnings(self) -> list[str]:
        return [f"Cảnh báo {i}: " + "w" * 90 for i in range(40)]


def test_huge_report_respects_discord_limits_and_keeps_caveats() -> None:
    embed = build_stats_embed("Base rate · HPG", _Huge())  # type: ignore[arg-type]
    _assert_limits(embed)
    assert embed.fields[-1].name == WARNINGS_NAME
    assert "Cảnh báo 0" in embed.fields[-1].value
    assert "còn" in embed.fields[-1].value  # caveats that did not fit are counted
    details = [f for f in embed.fields if f.name.startswith(DETAIL_NAME)]
    assert details and "không hiển thị được" in details[-1].value


def test_many_short_lines_never_exceed_25_fields() -> None:
    class _Many(_Huge):
        def detail_lines(self) -> list[str]:
            return ["z" * 1000 for _ in range(60)]

        def warnings(self) -> list[str]:
            return []

    embed = build_stats_embed("t", _Many())  # type: ignore[arg-type]
    _assert_limits(embed)


def test_forbidden_summary_is_rejected() -> None:
    with pytest.raises(ForbiddenLanguageError):
        build_stats_embed("t", _Huge("Giá sẽ tăng mạnh."))  # type: ignore[arg-type]


def test_pack_lines_never_splits_or_overflows() -> None:
    chunks = pack_lines(["a" * 600, "b" * 600, "", "c" * 2000])
    assert len(chunks) == 3
    assert all(len(c) <= FIELD_VALUE_LIMIT for c in chunks)
    assert chunks[2].endswith("…")


def test_error_embed_has_no_exception_text() -> None:
    embed = build_stats_error_embed("Drawdown · HPG")
    assert "Không tính được" in (embed.description or "")
    assert embed.footer.text == FOOTER
    assert check_plain_language(FOOTER) == FOOTER
