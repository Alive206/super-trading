from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from ingest.datasource.models import RawBar, RawFactor, RawStock
from ingest.datasource.symbols import is_symbol, split_symbol
from ingest.domain import BarRow, FactorRow, Period, Source, StockRow
from ingest.services.text import normalize_name, pinyin_abbr

PRICE_Q = Decimal("0.0001")
AMOUNT_Q = Decimal("0.01")
FACTOR_Q = Decimal("0.00000001")
PRICE_LIMIT = Decimal("100000000")
NAME_LIMIT = 64
PINYIN_LIMIT = 32


def clean_bars(
    symbol: str, period: Period, raw: Sequence[RawBar], source: Source
) -> tuple[list[BarRow], int]:
    """Keep rows that satisfy the kline_bar CHECK constraints. A later duplicate date wins."""
    by_date: dict[date, BarRow] = {}
    dropped = 0
    for bar in raw:
        row = _bar_row(symbol, period, bar, source)
        if row is None:
            dropped += 1
            continue
        if row.trade_date in by_date:
            dropped += 1
        by_date[row.trade_date] = row
    return sorted(by_date.values(), key=lambda r: r.trade_date), dropped


def clean_factors(symbol: str, raw: Sequence[RawFactor]) -> tuple[list[FactorRow], int]:
    by_date: dict[date, FactorRow] = {}
    dropped = 0
    for item in raw:
        if not math.isfinite(item.factor):
            dropped += 1
            continue
        factor = Decimal(str(item.factor)).quantize(FACTOR_Q, rounding=ROUND_HALF_UP)
        if factor <= 0:
            dropped += 1
            continue
        if item.trade_date in by_date:
            dropped += 1
        by_date[item.trade_date] = FactorRow(symbol, item.trade_date, factor)
    return sorted(by_date.values(), key=lambda r: r.trade_date), dropped


def clean_stocks(raw: Sequence[RawStock]) -> tuple[list[StockRow], int]:
    by_symbol: dict[str, StockRow] = {}
    dropped = 0
    for stock in raw:
        name = normalize_name(stock.name)
        if not is_symbol(stock.symbol) or not name or len(name) > NAME_LIMIT:
            dropped += 1
            continue
        if stock.symbol in by_symbol:
            dropped += 1
        _, exchange = split_symbol(stock.symbol)
        by_symbol[stock.symbol] = StockRow(
            symbol=stock.symbol,
            name=name,
            exchange=exchange,
            list_status=stock.list_status,
            list_date=stock.list_date,
            delist_date=stock.delist_date,
            pinyin_abbr=pinyin_abbr(name)[:PINYIN_LIMIT],
        )
    return list(by_symbol.values()), dropped


def _bar_row(symbol: str, period: Period, bar: RawBar, source: Source) -> BarRow | None:
    values = (bar.open, bar.high, bar.low, bar.close, bar.volume, bar.amount)
    if not all(math.isfinite(v) for v in values):
        return None
    open_ = _price(bar.open)
    high = _price(bar.high)
    low = _price(bar.low)
    close = _price(bar.close)
    if max(open_, high, low, close) >= PRICE_LIMIT:
        return None
    if low <= 0 or high < low or low > min(open_, close) or high < max(open_, close):
        return None
    volume = round(bar.volume)
    amount = Decimal(str(bar.amount)).quantize(AMOUNT_Q, rounding=ROUND_HALF_UP)
    if volume < 0 or amount < 0:
        return None
    return BarRow(
        symbol=symbol,
        period=period,
        trade_date=bar.trade_date,
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=volume,
        amount=amount,
        source=source,
    )


def _price(value: float) -> Decimal:
    return Decimal(str(value)).quantize(PRICE_Q, rounding=ROUND_HALF_UP)
