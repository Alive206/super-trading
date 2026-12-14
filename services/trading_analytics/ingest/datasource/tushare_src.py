from __future__ import annotations

import math
import threading
import time
from datetime import date
from typing import Any

from ingest.datasource.errors import SourceDisabledError, SourceError, SourceRateLimitedError
from ingest.datasource.models import RawBar, RawFactor, RawStock
from ingest.domain import Period

_BAR_API: dict[Period, str] = {"day": "daily", "week": "weekly", "month": "monthly"}
_CAL_EXCHANGE = "SSE"


class TushareSource:
    """Tushare Pro client. Raw bars: volume in lots (100 shares), amount in thousands of yuan."""

    def __init__(self, token: str, min_interval: float = 1.25) -> None:
        self._token = token
        self._min_interval = min_interval
        self._lock = threading.Lock()
        self._last_call = 0.0
        self._pro: Any = None

    @property
    def enabled(self) -> bool:
        return bool(self._token)

    def _client(self) -> Any:
        if not self._token:
            raise SourceDisabledError("TUSHARE_TOKEN is empty")
        if self._pro is None:
            import tushare as ts

            self._pro = ts.pro_api(self._token)
        return self._pro

    def _call(self, api: str, **params: str) -> list[dict[str, Any]]:
        pro = self._client()
        with self._lock:
            wait = self._min_interval - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()
            try:
                frame = getattr(pro, api)(**params)
            except Exception as exc:
                message = str(exc)
                if any(token in message.lower() for token in ("频率超", "超过频率", "rate limit")):
                    raise SourceRateLimitedError(f"tushare {api} rate limited") from exc
                raise SourceError(f"tushare {api} failed: {message}") from exc
        if frame is None:
            return []
        records: list[dict[str, Any]] = frame.to_dict("records")
        return records

    def bars(self, symbol: str, period: Period, start: date, end: date) -> list[RawBar]:
        records = self._call(
            _BAR_API[period],
            ts_code=symbol,
            start_date=_ymd(start),
            end_date=_ymd(end),
        )
        return [
            RawBar(
                trade_date=_parse_ymd(str(rec["trade_date"])),
                open=_num(rec["open"]),
                high=_num(rec["high"]),
                low=_num(rec["low"]),
                close=_num(rec["close"]),
                volume=_num(rec["vol"]) * 100,
                amount=_num(rec["amount"]) * 1000,
            )
            for rec in records
        ]

    def adj_factors(self, symbol: str, start: date, end: date) -> list[RawFactor]:
        records = self._call(
            "adj_factor",
            ts_code=symbol,
            start_date=_ymd(start),
            end_date=_ymd(end),
        )
        factors = [
            RawFactor(trade_date=_parse_ymd(str(rec["trade_date"])), factor=_num(rec["adj_factor"]))
            for rec in records
        ]
        factors.sort(key=lambda f: f.trade_date)
        return factors

    def trade_calendar(self, start: date, end: date) -> list[tuple[date, bool]]:
        records = self._call(
            "trade_cal",
            exchange=_CAL_EXCHANGE,
            start_date=_ymd(start),
            end_date=_ymd(end),
        )
        return [(_parse_ymd(str(rec["cal_date"])), int(rec["is_open"]) == 1) for rec in records]

    def stock_list(self) -> list[RawStock]:
        records = self._call("stock_basic", exchange="", list_status="L")
        return [
            RawStock(
                symbol=str(rec["ts_code"]),
                name=str(rec["name"]),
                list_status="L",
                list_date=_opt_ymd(rec.get("list_date")),
                delist_date=_opt_ymd(rec.get("delist_date")),
            )
            for rec in records
        ]


def _ymd(value: date) -> str:
    return value.strftime("%Y%m%d")


def _parse_ymd(value: str) -> date:
    return date(int(value[:4]), int(value[4:6]), int(value[6:8]))


def _opt_ymd(value: object) -> date | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    text = str(value).strip()
    if len(text) != 8 or not text.isdigit():
        return None
    return _parse_ymd(text)


def _num(value: object) -> float:
    if value is None:
        return math.nan
    return float(str(value))
