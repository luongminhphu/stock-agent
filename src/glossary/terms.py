"""Glossary term type and the in-memory index (lookup, search, detection in text).

Owner: glossary segment. Pure Python: no DB, no I/O. The index is built from the hand-written
seed (``terms_vi.SEED_TERMS``) plus approved AI suggestions (``service.GlossaryService``).

Matching rules:

* **Lookup** (``GlossaryIndex.get``) folds case, Vietnamese diacritics (``đ`` -> ``d``),
  ``-``/``_``/``–`` and repeated spaces, so ``"cat lo"``, ``"Cắt lỗ"``, ``"stop_loss"`` and
  ``"STOP-LOSS"`` all reach ``stop_loss``. It accepts the key, the display term and any alias.
* **Detection** (``GlossaryIndex.find``) keeps diacritics, so ``"mà"`` never matches ``MA`` and
  ``"sẵn"`` never matches ``"san"``. Multi-word Vietnamese aliases also match their
  no-diacritics form (``"cat lo"``). Short upper-case abbreviations (``MA``, ``EPS``, ``NAV``)
  match case-sensitively. Matches are leftmost-longest, on word boundaries, never overlapping.
  ``lookup_only`` aliases (``n``, ``đợt``) are used for lookup but never detected in text.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from src.stats.language import normalize

Level = Literal["co_ban", "chuyen_sau"]
Source = Literal["seed", "ai"]
LEVELS: tuple[Level, ...] = ("co_ban", "chuyen_sau")
AI_LABEL = "AI giải thích"

_SEPARATORS = re.compile(r"[\s\-_‐-―]+")
_CASE_SENSITIVE = re.compile(r"^[A-Z0-9/&:+\-]{1,4}$")


def fold(text: str) -> str:
    """Lookup form: no case, no diacritics, ``-``/``_``/dashes/spaces collapsed to one space."""
    return _SEPARATORS.sub(" ", normalize(text)).strip()


def strip_diacritics(text: str) -> str:
    cleaned = unicodedata.normalize("NFC", text).replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", cleaned)
    return unicodedata.normalize(
        "NFC", "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    )


@dataclass(frozen=True, slots=True)
class Term:
    key: str
    term: str
    definition: str
    example: str
    why: str
    level: Level = "co_ban"
    aliases: tuple[str, ...] = ()
    lookup_only: tuple[str, ...] = ()
    source: Source = "seed"
    ai_explained: bool = False

    @property
    def label(self) -> str | None:
        """UI badge: approved AI suggestions are shown as "AI giải thích"."""
        return AI_LABEL if self.ai_explained else None

    def lookup_forms(self) -> tuple[str, ...]:
        return (self.key, self.term, *self.aliases, *self.lookup_only)

    def detect_forms(self) -> tuple[str, ...]:
        forms: list[str] = [self.term, *self.aliases]
        for f in list(forms):
            plain = strip_diacritics(f)
            if plain != f and " " in f.strip():
                forms.append(plain)
        return tuple(dict.fromkeys(f.strip() for f in forms if f.strip()))


@dataclass(frozen=True, slots=True)
class TermMatch:
    key: str
    start: int
    end: int
    text: str


class DuplicateFormError(ValueError):
    """Two terms claim the same lookup form."""


@dataclass(slots=True)
class GlossaryIndex:
    terms: tuple[Term, ...]
    _by_form: dict[str, Term] = field(init=False, default_factory=dict)
    _by_detect: dict[str, str] = field(init=False, default_factory=dict)
    _pattern: re.Pattern[str] | None = field(init=False, default=None)

    def __post_init__(self) -> None:
        for t in self.terms:
            for form in t.lookup_forms():
                folded = fold(form)
                if not folded:
                    continue
                owner = self._by_form.get(folded)
                if owner is not None and owner.key != t.key:
                    raise DuplicateFormError(f"{form!r}: {owner.key} vs {t.key}")
                self._by_form[folded] = t
        alternatives: list[tuple[str, str]] = []
        for t in self.terms:
            for form in t.detect_forms():
                self._by_detect[_detect_key(form)] = t.key
                alternatives.append((form, t.key))
        # Longest first so the regex alternation is leftmost-longest at each position.
        alternatives.sort(key=lambda a: len(a[0]), reverse=True)
        if alternatives:
            body = "|".join(_alt_pattern(form) for form, _ in alternatives)
            self._pattern = re.compile(rf"(?<!\w)(?:{body})(?!\w)", re.IGNORECASE)

    # ── lookup ───────────────────────────────────────────────────────────────

    def get(self, key_or_alias: str) -> Term | None:
        return self._by_form.get(fold(key_or_alias))

    def owns_form(self, text: str) -> bool:
        return fold(text) in self._by_form

    def by_level(self, level: Level | None = None) -> list[Term]:
        items = [t for t in self.terms if level is None or t.level == level]
        return sorted(items, key=lambda t: fold(t.term))

    def search(self, query: str, limit: int = 20) -> list[Term]:
        """Terms whose key, display term or alias contains ``query`` (exact, prefix first)."""
        q = fold(query)
        if not q:
            return []
        ranked: dict[str, tuple[int, str, Term]] = {}
        for t in self.terms:
            best: int | None = None
            for form in t.lookup_forms():
                f = fold(form)
                rank = 0 if f == q else 1 if f.startswith(q) else 2 if q in f else None
                if rank is not None and (best is None or rank < best):
                    best = rank
            if best is not None:
                ranked[t.key] = (best, fold(t.term), t)
        return [t for _, _, t in sorted(ranked.values(), key=lambda r: (r[0], r[1]))][:limit]

    # ── detection ────────────────────────────────────────────────────────────

    def find(self, text: str) -> list[TermMatch]:
        """Glossary terms in ``text`` with spans; spans index the NFC form of ``text``."""
        if self._pattern is None or not text:
            return []
        src = unicodedata.normalize("NFC", text)
        out: list[TermMatch] = []
        for m in self._pattern.finditer(src):
            key = self._by_detect.get(_detect_key(m.group(0)))
            if key is not None:
                out.append(TermMatch(key=key, start=m.start(), end=m.end(), text=m.group(0)))
        return out


def _detect_key(form: str) -> str:
    return " ".join(unicodedata.normalize("NFC", form).split()).casefold()


def _alt_pattern(form: str) -> str:
    body = r"\s+".join(re.escape(part) for part in form.split())
    if _CASE_SENSITIVE.match(form) and any(c.isalpha() for c in form):
        return f"(?-i:{body})"
    return body


def build_index(terms: Iterable[Term]) -> GlossaryIndex:
    return GlossaryIndex(tuple(terms))
