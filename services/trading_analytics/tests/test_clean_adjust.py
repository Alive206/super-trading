from __future__ import annotations

import math
from datetime import date
from decimal import Decimal

from ingest.datasource.models import RawBar, RawFactor, RawStock
from ingest.domain import BarView
from ingest.services.adjustment import adjust_bars
from ingest.services.clean import clean_bars, clean_factors, clean_stocks


def _raw_bar(day: date, close: float, **over: float) -> RawBar:
    values: dict[str, float] = {
        "open": close,
        "high": close + 1,
        "low": close - 1,
        "close": close,
        "volume": 100.0,
        "amount": 1000.0,
    }
    values.update(over)
    return RawBar(trade_date=day, **values)


def _view(day: date, close: str, factor: str | None) -> BarView:
    price = Decimal(close)
    return BarView(
        trade_date=day,
        open=price,
        high=price,
        low=price,
        close=price,
        volume=100,
        amount=Decimal("1000"),
        factor=None if factor is None else Decimal(factor),
    )


def test_clean_bars_drops_invalid_rows_and_keeps_later_duplicate() -> None:
    day = date(2024, 1, 2)
    raw = [
        _raw_bar(day, 10.0),
        _raw_bar(day, 11.0),
        _raw_bar(date(2024, 1, 3), 10.0, high=5.0),
        _raw_bar(date(2024, 1, 4), 10.0, volume=math.nan),
        _raw_bar(date(2024, 1, 5), 2e8),
    ]
    rows, dropped = clean_bars("600519.SH", "day", raw, "akshare")
    assert [r.trade_date for r in rows] == [day]
    assert rows[0].close == Decimal("11.0000")
    assert rows[0].volume == 100
    assert dropped == 4


def test_clean_bars_sorts_ascending() -> None:
    raw = [_raw_bar(date(2024, 1, 3), 10.0), _raw_bar(date(2024, 1, 2), 10.0)]
    rows, dropped = clean_bars("600519.SH", "week", raw, "tushare")
    assert [r.trade_date for r in rows] == [date(2024, 1, 2), date(2024, 1, 3)]
    assert {r.period for r in rows} == {"week"}
    assert dropped == 0


def test_clean_factors_drops_nonfinite_nonpositive_and_duplicates() -> None:
    raw = [
        RawFactor(trade_date=date(2024, 1, 2), factor=1.5),
        RawFactor(trade_date=date(2024, 1, 2), factor=1.6),
        RawFactor(trade_date=date(2024, 1, 3), factor=math.inf),
        RawFactor(trade_date=date(2024, 1, 4), factor=0.0),
    ]
    rows, dropped = clean_factors("600519.SH", raw)
    assert [(r.trade_date, r.factor) for r in rows] == [(date(2024, 1, 2), Decimal("1.6"))]
    assert dropped == 3


def test_clean_stocks_normalizes_and_truncates_pinyin() -> None:
    long_name = "甲" * 40
    raw = [
        RawStock("600519.SH", "贵州茅台", "L", None, None),
        RawStock("bad", "无效", "L", None, None),
        RawStock("000001.SZ", "  ", "L", None, None),
        RawStock("000002.SZ", long_name, "L", None, None),
    ]
    rows, dropped = clean_stocks(raw)
    by_symbol = {r.symbol: r for r in rows}
    assert set(by_symbol) == {"600519.SH", "000002.SZ"}
    assert by_symbol["600519.SH"].pinyin_abbr == "GZMT"
    assert by_symbol["600519.SH"].exchange == "SH"
    assert len(by_symbol["000002.SZ"].pinyin_abbr) == 32
    assert dropped == 2


def test_adjust_qfq_scales_by_latest_over_factor() -> None:
    rows = [_view(date(2024, 1, 2), "10", "1"), _view(date(2024, 1, 3), "10", "2")]
    bars, adjusted = adjust_bars(rows, Decimal("2"), "qfq")
    assert adjusted is True
    assert [b["close"] for b in bars] == [20.0, 10.0]
    assert bars[0]["date"] == "2024-01-02"
    assert bars[0]["volume"] == 100
    assert bars[0]["amount"] == 1000.0


def test_adjust_raw_returns_unscaled_bars() -> None:
    rows = [_view(date(2024, 1, 2), "10", "1")]
    bars, adjusted = adjust_bars(rows, Decimal("2"), "raw")
    assert adjusted is False
    assert bars[0]["close"] == 10.0


def test_adjust_falls_back_to_raw_when_factor_missing() -> None:
    rows = [_view(date(2024, 1, 2), "10", "1"), _view(date(2024, 1, 3), "10", None)]
    bars, adjusted = adjust_bars(rows, Decimal("2"), "qfq")
    assert adjusted is False
    assert [b["close"] for b in bars] == [10.0, 10.0]


def test_adjust_falls_back_to_raw_without_latest_factor() -> None:
    rows = [_view(date(2024, 1, 2), "10", "1")]
    bars, adjusted = adjust_bars(rows, None, "qfq")
    assert adjusted is False
    assert bars[0]["close"] == 10.0
