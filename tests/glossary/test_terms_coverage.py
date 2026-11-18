"""Seed glossary coverage: every term the app shows has a plain, one-sentence explanation."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.glossary.service import seed_index
from src.glossary.terms import LEVELS, Term
from src.glossary.terms_vi import SEED_TERMS
from src.market.baserate import FEATURE_LABELS
from src.stats.language import count_sentences, find_forbidden

ROOT = Path(__file__).resolve().parents[2]
GLOSSARY_MD = ROOT / "docs" / "glossary.md"
SIM_METRICS_JS = ROOT / "src" / "api" / "static" / "app" / "js" / "screens" / "sim" / "metrics.js"
# docs/glossary.md rule 7: exchange / index abbreviations kept as is.
ABBREVIATIONS = ("HOSE", "HNX", "UPCoM", "VN-Index", "VN30", "VN30F1M", "RSI", "ATR", "MA", "NAV")


def _english_terms() -> list[str]:
    """English column of every table under "## Bảng thuật ngữ", split into single terms."""
    text = GLOSSARY_MD.read_text(encoding="utf-8")
    section = text.split("## Bảng thuật ngữ", 1)[1].split("## Giữ tiếng Việt", 1)[0]
    terms: list[str] = []
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 2 or set(cells[1]) <= set("-: ") or cells[1] == "English":
            continue
        english = re.sub(r"\([^)]*\)", "", cells[1])
        terms += [p.strip() for p in english.split(" / ") if p.strip()]
    return terms


def _reason_labels() -> list[str]:
    js = SIM_METRICS_JS.read_text(encoding="utf-8")
    body = re.search(r"export const REASON = \{([^}]*)\}", js)
    assert body, "REASON not found in sim/metrics.js"
    return re.findall(r":\s*'([^']+)'", body.group(1))


def test_markdown_parser_sees_the_tables() -> None:
    terms = _english_terms()
    assert len(terms) > 80
    assert {"P&L", "Stop-loss", "Leading", "Lagging", "Thuận Signal", "Reward/Risk"} <= set(terms)


@pytest.mark.parametrize("term", _english_terms())
def test_every_glossary_md_term_has_an_entry(term: str) -> None:
    assert seed_index().get(term) is not None, term


@pytest.mark.parametrize("term", ABBREVIATIONS)
def test_abbreviations_have_an_entry(term: str) -> None:
    assert seed_index().get(term) is not None, term


@pytest.mark.parametrize(
    "label", [label for group in FEATURE_LABELS.values() for label in group.values()]
)
def test_every_feature_label_contains_a_term(label: str) -> None:
    assert seed_index().find(label), label


def test_reason_labels_parsed() -> None:
    assert _reason_labels() == [
        "Signal đảo chiều",
        "Stop-loss",
        "Take-profit",
        "Đóng cuối ngày",
        "Chuyển kỳ",
        "Dừng Simulator",
    ]


@pytest.mark.parametrize("label", _reason_labels())
def test_every_sim_reason_label_has_an_entry(label: str) -> None:
    idx = seed_index()
    assert idx.get(label) is not None or idx.find(label), label


@pytest.mark.parametrize("term", SEED_TERMS, ids=lambda t: t.key)
def test_definition_is_one_plain_sentence(term: Term) -> None:
    assert count_sentences(term.definition) == 1, term.definition
    for text in (term.definition, term.example, term.why):
        assert text.strip() and not find_forbidden(text), text
    assert term.level in LEVELS
    assert term.source == "seed" and not term.ai_explained


def test_seed_size_keys_and_levels() -> None:
    keys = [t.key for t in SEED_TERMS]
    assert len(keys) == len(set(keys))
    assert all(re.fullmatch(r"[a-z0-9_]+", k) for k in keys)
    assert 80 <= len(SEED_TERMS) <= 150
    assert {t.level for t in SEED_TERMS} == set(LEVELS)
