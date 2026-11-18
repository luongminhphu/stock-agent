"""Language guard: no forecasts, no buy/sell advice; plain summaries stay within the rules."""

from __future__ import annotations

import re

import pytest

from src.stats import (
    And,
    DrawdownFromHigh,
    ForbiddenLanguageError,
    PriceVsMA,
    ReturnOver,
    RsiBand,
    Universe,
    VolumeRatio,
    check_plain_language,
    conditional_returns,
    find_forbidden,
)
from src.stats.language import count_sentences, normalize
from tests.stats.factories import frame_from_closes, random_frame

ZWSP = chr(0x200B)


@pytest.mark.parametrize(
    "text",
    [
        "Giá sẽ tăng trong tháng tới.",
        "Cổ phiếu này SẼ GIẢM mạnh.",
        "co phieu se tang",
        "FPT sẽ còn tăng",
        "giá sẽ tiếp tục giảm",
        "Giá sẽ lên 100.000",
        "VNM sẽ hồi phục",
        f"giá sẽ{ZWSP}tăng",
        f"giá sẽ tă{ZWSP}ng",
        "giá  sẽ \n tăng",
        "Bạn nên mua ngay.",
        "NÊN BÁN",
        "nen ban",
        "Nên mua vào",
        "nên chốt lời",
        "nên cắt lỗ",
        "Khuyến nghị mua FPT",
        "chắc chắn tăng",
        "Dự báo giá tăng",
        "Gia se tang",
        "sẽ tăng",  # decomposed diacritics (NFD)
    ],
)
def test_forbidden_phrases_rejected(text):
    assert find_forbidden(text)
    with pytest.raises(ForbiddenLanguageError):
        check_plain_language(text)


@pytest.mark.parametrize(
    "text",
    [
        "29/47 lần giá cao hơn sau 1 tháng.",
        "Tính mọi ngày cùng giai đoạn thì 55/100 ngày giá cao hơn (55%).",
        "Giá Close trên MA50 và lợi nhuận 20 phiên gần nhất không quá −5,0%.",
        "Giá đã giảm 20% so với đỉnh.",
        "Mua hay bán là quyết định của bạn.",
        "Khối lượng tăng gấp 2 lần trung bình.",
        "Sẽ có thêm dữ liệu sau phiên hôm nay.",
    ],
)
def test_neutral_text_accepted(text):
    assert find_forbidden(text) == []
    assert check_plain_language(text) == text


def test_normalize_strips_diacritics_and_case():
    assert normalize("  SẼ   Tăng  Đỉnh ") == "se tang dinh"


def test_count_sentences_ignores_number_separators():
    assert count_sentences("Có 1.965/3.892 ngày giá cao hơn (50,5%). Câu hai.") == 2
    assert count_sentences("Một câu không dấu chấm") == 1


def _fixtures():
    frames = {t: random_frame(1300, seed=i, ticker=t) for i, t in enumerate(["AAA", "BBB"])}
    short = frame_from_closes([10000 + i for i in range(40)], ticker="NEW")
    frames["NEW"] = short
    conditions = [
        PriceVsMA(window=50, side="above"),
        ReturnOver(lookback=20, op="lte", threshold=-0.1),
        DrawdownFromHigh(op="lte", threshold=-0.3),
        VolumeRatio(op="gte", threshold=2.5),
        RsiBand(low=0, high=25),
        And(conditions=[PriceVsMA(window=200, side="below"), RsiBand(low=0, high=30)]),
        ReturnOver(lookback=1, op="gte", threshold=5.0),  # never true
    ]
    targets: list[str | Universe] = ["AAA", "NEW", Universe("VN30 thử", ("AAA", "BBB", "XXX"))]
    for target in targets:
        for cond in conditions:
            result = conditional_returns(target, cond, frames=frames)
            for h in (5, 20, 60, 250):
                yield result, h


def test_plain_summaries_pass_validator_and_rules():
    seen = 0
    for result, h in _fixtures():
        text = result.plain_summary(h)
        assert find_forbidden(text) == [], text
        assert count_sentences(text) <= 2, text
        stats = result.horizon(h)
        if stats.n_episodes:
            # Frequency first: "x/n lần giá cao hơn sau <horizon>".
            assert re.search(r"\d+/\d+ lần giá cao hơn sau ", text), text
            assert f"/{stats.n_episodes} lần" in text.replace(".", "")
        if 0 < stats.n_episodes < 30:
            assert "kém tin cậy" in text
        for line in result.detail_lines() + result.warnings():
            assert find_forbidden(line) == [], line
        seen += 1
    assert seen == 3 * 7 * 4


def test_default_summary_uses_one_month_horizon():
    frame = random_frame(600)
    result = conditional_returns("AAA", PriceVsMA(window=20, side="above"), frames={"AAA": frame})
    assert "sau 1 tháng" in result.plain_summary()
    assert result.plain_summary() == result.plain_summary(20)
