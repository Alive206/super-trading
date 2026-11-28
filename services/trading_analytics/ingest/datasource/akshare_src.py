from __future__ import annotations

import contextlib
import io
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

import akshare as ak

from ingest.datasource.errors import SourceError
from ingest.datasource.models import RawBar, RawFactor, RawStock
from ingest.datasource.symbols import em_code, sina_code, to_symbol

SINA_SENTINEL = date(1900, 1, 1)
_PERIOD_EM = {"day": "daily", "week": "weekly", "month": "monthly"}


def _silent(call: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """AkShare prints a tqdm bar to stderr. Keep it out of the service log."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        return call(*args, **kwargs)


def _to_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _rows(frame: Any) -> list[tuple[Any, ...]]:
    if frame is None or frame.empty:
        return []
    return [tuple(r) for r in frame.itertuples(index=False)]


def em_bars(symbol: str, period: str, start: date, end: date) -> list[RawBar]:
    """Read columns by position because EastMoney headers are localized.

    Volume arrives in lots of 100 shares and is converted to shares here.
    """
    try:
        frame = _silent(
            ak.stock_zh_a_hist_em,
            symbol=em_code(symbol),
            period=_PERIOD_EM[period],
            start_date=start.strftime("%Y%m%d"),
            end_date=end.strftime("%Y%m%d"),
            adjust="",
        )
        return [
            RawBar(
                trade_date=_to_date(v[0]),
                open=float(v[2]),
                close=float(v[3]),
                high=float(v[4]),
                low=float(v[5]),
                volume=float(v[6]) * 100,
                amount=float(v[7]),
            )
            for v in _rows(frame)
        ]
    except Exception as exc:
        raise SourceError(f"eastmoney {period} {symbol} failed: {exc}") from exc


def sina_factors(symbol: str) -> list[RawFactor]:
    """The Sina series is descending and starts with a 1900-01-01 sentinel, which is dropped."""
    try:
        frame = _silent(ak.stock_zh_a_hist_sina, symbol=sina_code(symbol), adjust="qfq-factor")
        factors = [
            RawFactor(trade_date=_to_date(v[0]), factor=float(v[1]))
            for v in _rows(frame)
            if _to_date(v[0]) != SINA_SENTINEL
        ]
    except Exception as exc:
        raise SourceError(f"sina qfq-factor {symbol} failed: {exc}") from exc
    factors.sort(key=lambda f: f.trade_date)
    return factors


def stock_list() -> list[RawStock]:
    try:
        frame = _silent(ak.stock_info_a_code_name)
        stocks = [
            RawStock(
                symbol=symbol,
                name=str(v[1]),
                list_status="L",
                list_date=None,
                delist_date=None,
            )
            for v in _rows(frame)
            if (symbol := to_symbol(str(v[0]))) is not None
        ]
    except Exception as exc:
        raise SourceError(f"akshare stock list failed: {exc}") from exc
    if not stocks:
        raise SourceError("akshare stock list is empty")
    return stocks


def trade_calendar() -> list[date]:
    try:
        frame = _silent(ak.calendar_trade_date_hist_sina)
        return [_to_date(v) for v in frame["trade_date"].tolist()]
    except Exception as exc:
        raise SourceError(f"akshare trade calendar failed: {exc}") from exc
