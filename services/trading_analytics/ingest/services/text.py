from __future__ import annotations

import unicodedata

from pypinyin import Style, lazy_pinyin


def normalize_name(name: str) -> str:
    """Fold full-width forms to ASCII and drop all whitespace."""
    folded = unicodedata.normalize("NFKC", name)
    return "".join(folded.split())


def pinyin_abbr(name: str) -> str:
    """First letters of each character's pinyin, upper-cased. 贵州茅台 becomes GZMT."""
    letters = lazy_pinyin(normalize_name(name), style=Style.FIRST_LETTER)
    return "".join(ch for ch in "".join(letters) if ch.isalnum()).upper()


def escape_like(value: str) -> str:
    """Escape LIKE wildcards. PostgreSQL uses backslash as the default LIKE escape."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
