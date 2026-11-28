from __future__ import annotations

import pytest

from ingest.datasource.symbols import (
    em_code,
    exchange_of,
    is_symbol,
    sina_code,
    split_symbol,
    to_symbol,
)
from ingest.services.text import escape_like, normalize_name, pinyin_abbr


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("万科Ａ", "万科A"), (" 平安 银行 ", "平安银行"), ("ST华夏", "ST华夏")],
)
def test_normalize_name_folds_width_and_drops_spaces(raw: str, expected: str) -> None:
    assert normalize_name(raw) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [("贵州茅台", "GZMT"), ("平安银行", "PAYH"), ("ST华夏", "STHX"), ("万科A", "WKA")],
)
def test_pinyin_abbr(name: str, expected: str) -> None:
    assert pinyin_abbr(name) == expected


def test_escape_like_escapes_wildcards_and_backslash() -> None:
    assert escape_like("50%_\\x") == "50\\%\\_\\\\x"


@pytest.mark.parametrize(
    ("code", "exchange"),
    [("600519", "SH"), ("000001", "SZ"), ("300750", "SZ"), ("830001", "BJ"), ("920001", "BJ")],
)
def test_exchange_of(code: str, exchange: str) -> None:
    assert exchange_of(code) == exchange


@pytest.mark.parametrize("code", ["700001", "12345", "ABCDEF", "1000001"])
def test_exchange_of_rejects_non_a_share(code: str) -> None:
    assert exchange_of(code) is None


def test_symbol_helpers() -> None:
    assert to_symbol("600519") == "600519.SH"
    assert to_symbol("700001") is None
    assert is_symbol("600519.SH")
    assert not is_symbol("600519.sh")
    assert not is_symbol("60051.SH")
    assert split_symbol("000001.SZ") == ("000001", "SZ")
    assert em_code("600519.SH") == "600519"
    assert sina_code("600519.SH") == "sh600519"
