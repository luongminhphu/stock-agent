"""Lookup (case/diacritics-insensitive) and detection of terms in text."""

from __future__ import annotations

import pytest

from src.glossary.service import seed_index
from src.glossary.terms import DuplicateFormError, Term, build_index


@pytest.mark.parametrize(
    ("query", "key"),
    [
        ("stop_loss", "stop_loss"),
        ("STOP-LOSS", "stop_loss"),
        ("Cắt lỗ", "stop_loss"),
        ("cat lo", "stop_loss"),
        ("CAT  LO", "stop_loss"),
        ("gia von binh quan", "avg_cost"),
        ("ky quy", "margin"),
        ("gia tran", "ceiling"),
        ("ngay gdkhq", "ex_date"),
        ("tien le", "base_rate"),
        ("n", "sample"),
        ("dot", "sample"),
        ("p90", "p10_p90"),
        ("benjamini-hochberg", "benjamini_hochberg"),
        ("moi ngay cung giai doan", "baseline"),
    ],
)
def test_lookup_is_case_and_diacritics_insensitive(query: str, key: str) -> None:
    term = seed_index().get(query)
    assert term is not None and term.key == key


def test_unknown_lookup_is_none() -> None:
    assert seed_index().get("không có thuật ngữ này") is None


def _found(text: str) -> list[tuple[str, str]]:
    return [(m.key, m.text) for m in seed_index().find(text)]


def test_find_longest_match_wins() -> None:
    assert _found("Unrealized P&L hôm nay") == [("unrealized_pnl", "Unrealized P&L")]
    assert _found("Max drawdown −30%") == [("max_drawdown", "Max drawdown")]
    assert _found("Vùng cao của biên độ 52 tuần") == [("range_52w", "biên độ 52 tuần")]
    assert _found("VN30F1M cao hơn VN30") == [("vn30f", "VN30F1M"), ("vn30", "VN30")]


def test_find_respects_word_boundaries() -> None:
    assert _found("MA50") == [("ma50", "MA50")]  # not MA + 50
    assert _found("MA20 và MA") == [("moving_average", "MA")]  # MA20 is not "MA"
    assert _found("Mẫu nhỏ") == [("small_sample", "Mẫu nhỏ")]
    assert _found("Không phải Lagginged hay xLeading") == []
    assert _found("NAVIGATION") == []


def test_find_keeps_diacritics_and_case_for_abbreviations() -> None:
    assert _found("mà thôi") == []  # "mà" is not MA
    assert _found("ma50 viết thường") == []  # short abbreviations are case-sensitive
    assert _found("sổ sách") == []  # "sổ" (Book) is lookup-only


def test_find_no_diacritics_multiword_alias() -> None:
    assert _found("dat cat lo o 45.000") == [("stop_loss", "cat lo")]


def test_find_spans_index_the_text() -> None:
    text = "Giá chạm Stop-loss, Base rate 7/11"
    matches = seed_index().find(text)
    assert [text[m.start : m.end] for m in matches] == ["Stop-loss", "Base rate"]


def test_lookup_only_aliases_are_not_detected() -> None:
    assert _found("n = 12, 20 phiên") == []


def test_duplicate_forms_are_rejected() -> None:
    a = Term(key="a", term="Alpha", definition="x.", example="x", why="x")
    b = Term(key="b", term="ALPHA", definition="x.", example="x", why="x")
    with pytest.raises(DuplicateFormError):
        build_index([a, b])


def test_search_and_levels() -> None:
    idx = seed_index()
    hits = idx.search("drawdown")
    assert [t.key for t in hits[:2]] == ["drawdown", "max_drawdown"]
    basic = idx.by_level("co_ban")
    assert basic and all(t.level == "co_ban" for t in basic)
    assert len(basic) + len(idx.by_level("chuyen_sau")) == len(idx.terms)
