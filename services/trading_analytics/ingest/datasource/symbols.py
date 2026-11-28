from __future__ import annotations

import re

_SYMBOL_RE = re.compile(r"^\d{6}\.(SH|SZ|BJ)$")
_CODE_RE = re.compile(r"^\d{6}$")


def exchange_of(code: str) -> str | None:
    """Map a six-digit A-share code to its exchange. Returns None for non-A-share codes."""
    if not _CODE_RE.match(code):
        return None
    if code.startswith("6"):
        return "SH"
    if code.startswith(("0", "3")):
        return "SZ"
    if code.startswith(("8", "920")):
        return "BJ"
    return None


def to_symbol(code: str) -> str | None:
    exchange = exchange_of(code)
    return f"{code}.{exchange}" if exchange else None


def is_symbol(value: str) -> bool:
    return _SYMBOL_RE.match(value) is not None


def split_symbol(symbol: str) -> tuple[str, str]:
    code, exchange = symbol.split(".")
    return code, exchange


def em_code(symbol: str) -> str:
    return split_symbol(symbol)[0]


def sina_code(symbol: str) -> str:
    code, exchange = split_symbol(symbol)
    return f"{exchange.lower()}{code}"
