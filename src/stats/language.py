"""Plain-language guard for user-facing statistics text.

The app never forecasts and never tells the user to buy or sell. ``find_forbidden`` matches on
a normalised form of the text (lower case, Vietnamese diacritics removed, ``đ`` -> ``d``,
zero-width characters dropped, whitespace collapsed) so "SẼ TĂNG", "se tang" and
"sẽ<zero-width space>tăng" are all caught. Matching is deliberately conservative: a harmless
phrase such as "sẽ tăng cường" is rejected too, which is cheaper than letting a forecast
through. Step 2 (AI explanations) reuses this module.
"""

from __future__ import annotations

import re
import unicodedata

_ZW_CHARS = "\u200b\u200c\u200d\u2060\ufeff\u00ad"
_ZERO_WIDTH: dict[int, str | None] = dict.fromkeys(map(ord, _ZW_CHARS), None)
_ZERO_WIDTH_SPACE: dict[int, str | None] = dict.fromkeys(map(ord, _ZW_CHARS), " ")

# Patterns run on normalised text (see ``normalize``).
_MOVE = r"(?:tang|giam|len|xuong|tang gia|giam gia|hoi phuc|bat tang|dao chieu)"
_BRIDGE = r"(?:(?:con|tiep|tiep tuc|chac chan|co the|nhieu kha nang|kha nang|van)\s+)?"
_FORBIDDEN: dict[str, re.Pattern[str]] = {
    "dự báo giá (sẽ tăng/giảm)": re.compile(rf"\bse\s+{_BRIDGE}{_MOVE}\b"),
    "khuyến nghị mua/bán (nên mua/bán)": re.compile(
        r"\bnen\s+(?:(?:mua|ban)\b|gom\b|chot loi\b|cat lo\b|xuong tien\b|vao lenh\b)"
    ),
    "khuyến nghị mua/bán": re.compile(r"\bkhuyen nghi\s+(?:mua|ban|nam giu)\b"),
    "khẳng định chắc chắn": re.compile(rf"\bchac chan\s+(?:se\s+)?{_MOVE}\b"),
    "dự báo giá": re.compile(r"\bdu bao\s+(?:gia\s+)?(?:tang|giam)\b"),
}


def normalize(text: str, *, zero_width_as_space: bool = False) -> str:
    """Lower case, no diacritics, ``đ`` -> ``d``, single spaces.

    Zero-width characters are dropped (default) or turned into spaces; ``find_forbidden``
    checks both forms so they can neither glue two words nor split one.
    """
    table = _ZERO_WIDTH_SPACE if zero_width_as_space else _ZERO_WIDTH
    cleaned = unicodedata.normalize("NFC", text).translate(table)
    cleaned = cleaned.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", cleaned)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped.casefold()).strip()


def find_forbidden(text: str) -> list[str]:
    """Names of the forbidden phrase groups found in ``text`` (empty list = acceptable)."""
    forms = (normalize(text), normalize(text, zero_width_as_space=True))
    return [name for name, p in _FORBIDDEN.items() if any(p.search(f) for f in forms)]


def is_plain_language(text: str) -> bool:
    return not find_forbidden(text)


class ForbiddenLanguageError(ValueError):
    def __init__(self, text: str, found: tuple[str, ...]) -> None:
        super().__init__(f"forbidden wording: {', '.join(found)}")
        self.text = text
        self.found = found


def check_plain_language(text: str) -> str:
    """Return ``text`` unchanged, or raise ``ForbiddenLanguageError``."""
    found = find_forbidden(text)
    if found:
        raise ForbiddenLanguageError(text, tuple(found))
    return text


def count_sentences(text: str) -> int:
    """Sentences end with ``.``, ``!`` or ``?`` followed by a space or the end of the text.

    Numbers in user-facing text use a decimal comma (``2,5%``), so a period never sits inside
    a number.
    """
    parts = [p for p in re.split(r"[.!?](?:\s+|$)", text.strip()) if p.strip()]
    return len(parts)
