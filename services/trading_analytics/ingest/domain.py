from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

Period = Literal["day", "week", "month"]
Source = Literal["tushare", "akshare", "tencent"]
JobType = Literal["stock_list", "daily_incr", "backfill", "single_sync"]
Adjust = Literal["qfq", "raw"]

PERIODS: tuple[Period, ...] = ("day", "week", "month")


@dataclass(frozen=True)
class StockRow:
    symbol: str
    name: str
    exchange: str
    list_status: str
    list_date: date | None
    delist_date: date | None
    pinyin_abbr: str


@dataclass(frozen=True)
class BarRow:
    symbol: str
    period: Period
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    amount: Decimal
    source: Source


@dataclass(frozen=True)
class FactorRow:
    symbol: str
    trade_date: date
    factor: Decimal


@dataclass(frozen=True)
class SearchHit:
    symbol: str
    name: str
    exchange: str
    pinyin_abbr: str


@dataclass(frozen=True)
class BarView:
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    amount: Decimal
    factor: Decimal | None


@dataclass(frozen=True)
class BarSeries:
    latest_factor: Decimal | None
    rows: list[BarView]


@dataclass(frozen=True)
class Counts:
    fetched: int = 0
    written: int = 0
    dropped: int = 0

    def __add__(self, other: Counts) -> Counts:
        return Counts(
            self.fetched + other.fetched,
            self.written + other.written,
            self.dropped + other.dropped,
        )
