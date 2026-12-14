from __future__ import annotations

import logging
from datetime import date, timedelta

from ingest.datasource import akshare_src
from ingest.datasource.errors import SourceError, SourceRateLimitedError
from ingest.datasource.fetch import call_with_retry
from ingest.datasource.models import RawBar, RawFactor, RawStock
from ingest.datasource.tushare_src import TushareSource
from ingest.domain import Period, Source
from shared.settings import settings

log = logging.getLogger(__name__)

_tushare = TushareSource(settings.tushare_token)


async def fetch_stocks() -> tuple[list[RawStock], Source]:
    try:
        stocks = await call_with_retry(_tushare.stock_list, label="tushare stock_basic")
        return stocks, "tushare"
    except SourceError as exc:
        log.warning("tushare stock list unavailable, using akshare: %s", exc)
    stocks = await call_with_retry(akshare_src.stock_list, label="akshare stock list")
    return stocks, "akshare"


async def fetch_calendar(start: date, end: date) -> list[tuple[date, bool]]:
    try:
        return await call_with_retry(_tushare.trade_calendar, start, end, label="tushare trade_cal")
    except SourceError as exc:
        log.warning("tushare trade calendar unavailable, using akshare: %s", exc)
    open_days = set(await call_with_retry(akshare_src.trade_calendar, label="akshare trade_cal"))
    if not open_days:
        return []
    last_known = min(end, max(open_days))
    return [(day, day in open_days) for day in _days(start, last_known)]


async def fetch_bars(
    symbol: str, period: Period, start: date, end: date
) -> tuple[list[RawBar], Source]:
    label = f"{period} {symbol}"
    try:
        bars = await call_with_retry(
            _tushare.bars, symbol, period, start, end, label=f"tushare {label}"
        )
        if bars:
            return bars, "tushare"
        log.warning("tushare %s returned no bars, trying akshare", label)
    except SourceRateLimitedError:
        # A provider limit applies to the account, not just this symbol; avoid a retry storm.
        raise
    except SourceError as exc:
        log.warning("tushare %s unavailable, using akshare: %s", label, exc)
    bars = await call_with_retry(
        akshare_src.em_bars, symbol, period, start, end, label=f"akshare {label}"
    )
    return bars, "akshare"


async def fetch_factors(symbol: str, start: date, end: date) -> tuple[list[RawFactor], Source]:
    try:
        factors = await call_with_retry(
            _tushare.adj_factors, symbol, start, end, label=f"tushare adj_factor {symbol}"
        )
        return factors, "tushare"
    except SourceError as exc:
        log.warning("tushare adj_factor %s unavailable, using akshare: %s", symbol, exc)
    factors = await call_with_retry(
        akshare_src.sina_factors, symbol, label=f"akshare qfq-factor {symbol}"
    )
    return factors, "akshare"


def _days(start: date, end: date) -> list[date]:
    count = (end - start).days + 1
    return [start + timedelta(days=i) for i in range(max(count, 0))]
