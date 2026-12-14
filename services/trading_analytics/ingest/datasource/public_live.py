"""Read-only Tencent/Sina quotes and minutes, normalized to shares and yuan."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal
from typing import Any

import httpx

from ingest.datasource.errors import SourceError
from ingest.datasource.live import number, price
from ingest.datasource.symbols import sina_code, split_symbol
from ingest.timeutil import TZ
from shared.timeouts import MARKET_SOURCE_SECONDS

INDEXES = (
    ("000001.SH", "上证指数"),
    ("399001.SZ", "深证成指"),
    ("399006.SZ", "创业板指"),
)


def _get(url: str, *, sina: bool = False, params: dict[str, str] | None = None) -> httpx.Response:
    try:
        response = httpx.get(
            url,
            params=params,
            headers={"Referer": "https://finance.sina.com.cn/" if sina else "https://gu.qq.com/"},
            timeout=MARKET_SOURCE_SECONDS,
        )
        response.raise_for_status()
        return response
    except httpx.HTTPError as exc:
        raise SourceError("public market HTTP request failed") from exc


def _fields(symbols: list[str], *, sina: bool) -> dict[str, list[str]]:
    codes = [sina_code(symbol) for symbol in symbols]
    url = ("https://hq.sinajs.cn/list=" if sina else "https://qt.gtimg.cn/q=") + ",".join(codes)
    response = _get(url, sina=sina)
    text = response.content.decode("gb18030", errors="replace")
    pattern = r'(?:var\s+hq_str_|v_)([a-z]{2}\d{6})="([^"\r\n]*)";'
    return {code: raw.split("," if sina else "~") for code, raw in re.findall(pattern, text)}


def _quote(symbol: str, fields: list[str], *, sina: bool) -> dict[str, Any]:
    code, _ = split_symbol(symbol)
    if len(fields) < (32 if sina else 40) or (not sina and fields[2] != code):
        raise SourceError("missing or mismatched public quote")
    latest = price(fields[3])
    previous = price(fields[2 if sina else 4])
    if latest is None or previous is None:
        raise SourceError("public quote has no valid price")

    def levels(ask: bool) -> list[dict[str, Any]]:
        start = (20 if ask else 10) if sina else (19 if ask else 9)
        result = []
        for offset in range(5):
            i = start + 2 * offset
            level_price = price(fields[i + 1 if sina else i])
            volume = number(fields[i if sina else i + 1])
            result.append(
                {
                    "level": offset + 1,
                    "price": level_price,
                    "volume": (
                        volume * (1 if sina else 100)
                        if volume is not None and volume >= 0 and level_price is not None
                        else None
                    ),
                }
            )
        return result

    change = Decimal(str(latest)) - Decimal(str(previous))
    volume = number(fields[8 if sina else 6])
    amount = number(fields[9 if sina else 37])

    def metric(index: int, multiplier: int = 1) -> float | None:
        value = number(fields[index]) if not sina and len(fields) > index else None
        return value * multiplier if value is not None else None

    # Tencent quote: turnover %, trailing PE, circulating/total cap (100m yuan), volume ratio.
    precise_amount = metric(57, 10000)
    total_volume = volume * (1 if sina else 100) if volume is not None and volume >= 0 else None
    total_amount = (
        precise_amount
        if precise_amount is not None
        else (amount * (1 if sina else 10000) if amount is not None and amount >= 0 else None)
    )
    return {
        "symbol": symbol,
        "price": latest,
        "previousClose": previous,
        "open": price(fields[1 if sina else 5]),
        "high": price(fields[4 if sina else 33]),
        "low": price(fields[5 if sina else 34]),
        "change": float(change),
        "changePct": float(change / Decimal(str(previous)) * 100),
        "volume": total_volume,
        "amount": total_amount,
        "average": total_amount / total_volume
        if total_amount is not None and total_volume
        else None,
        "turnoverRate": metric(38),
        "pe": metric(39),
        "floatMarketCap": metric(44, 100000000),
        "marketCap": metric(45, 100000000),
        "volumeRatio": metric(49),
        "bids": levels(False),
        "asks": levels(True),
        "fetchedAt": int(datetime.now(TZ).timestamp() * 1000),
        "source": "sina" if sina else "tencent",
    }


def tencent_quote(symbol: str) -> dict[str, Any]:
    return _quote(symbol, _fields([symbol], sina=False).get(sina_code(symbol), []), sina=False)


def sina_quote(symbol: str) -> dict[str, Any]:
    return _quote(symbol, _fields([symbol], sina=True).get(sina_code(symbol), []), sina=True)


def _indices(*, sina: bool) -> list[dict[str, Any]]:
    rows = _fields([symbol for symbol, _ in INDEXES], sina=sina)
    items = []
    for symbol, name in INDEXES:
        fields = rows.get(sina_code(symbol), [])
        if len(fields) < (4 if sina else 33):
            raise SourceError("incomplete public index response")
        latest, previous = price(fields[3]), price(fields[2 if sina else 4])
        if latest is None or previous is None:
            raise SourceError("public index has no valid price")
        items.append(
            {
                "symbol": symbol,
                "name": name,
                "price": latest,
                "changePct": float((Decimal(str(latest)) / Decimal(str(previous)) - 1) * 100),
            }
        )
    return items


def tencent_indices() -> list[dict[str, Any]]:
    return _indices(sina=False)


def sina_indices() -> list[dict[str, Any]]:
    return _indices(sina=True)


def _session(local: datetime) -> bool:
    minute = local.hour * 60 + local.minute
    return 570 <= minute <= 690 or 780 <= minute <= 900


def tencent_minutes(symbol: str) -> list[dict[str, Any]]:
    code = sina_code(symbol)
    try:
        payload = _get(
            "https://web.ifzq.gtimg.cn/appstock/app/day/query", params={"code": code}
        ).json()
        if payload.get("code") != 0:
            raise SourceError("Tencent minutes rejected")
        days = payload["data"][code]["data"]
        points = {}
        for day in days:
            previous_volume = Decimal(0)
            previous_amount = Decimal(0)
            # Values are cumulative lots/yuan, unlike EastMoney's per-minute values.
            by_minute = {text.split()[0]: text for text in day["data"]}
            for _, text in sorted(by_minute.items()):
                hhmm, raw_price, raw_volume, raw_amount = text.split()
                local = datetime.strptime(day["date"] + hhmm, "%Y%m%d%H%M").replace(tzinfo=TZ)
                if not _session(local):
                    continue
                latest = price(raw_price)
                volume = Decimal(raw_volume) * 100
                amount = Decimal(raw_amount)
                if (
                    latest is None
                    or not volume.is_finite()
                    or not amount.is_finite()
                    or volume < previous_volume
                    or amount < previous_amount
                ):
                    raise SourceError("invalid cumulative Tencent minutes")
                timestamp = int(local.timestamp() * 1000)
                points[timestamp] = {
                    "time": timestamp,
                    "price": latest,
                    "average": float(amount / volume) if volume > 0 else None,
                    "volume": float(volume - previous_volume),
                    "amount": float(amount - previous_amount),
                }
                previous_volume, previous_amount = volume, amount
        if not points:
            raise SourceError("empty Tencent minutes")
        return [points[t] for t in sorted(points)]
    except SourceError:
        raise
    except Exception as exc:
        raise SourceError("invalid Tencent minutes response") from exc


def sina_minutes(symbol: str) -> list[dict[str, Any]]:
    try:
        rows = _get(
            "https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData",
            sina=True,
            params={"symbol": sina_code(symbol), "scale": "1", "ma": "no", "datalen": "1200"},
        ).json()
        if not isinstance(rows, list) or not rows:
            raise SourceError("empty Sina minutes")
        by_time = {str(row["day"]): row for row in rows}
        points = []
        for text, row in sorted(by_time.items()):
            local = datetime.fromisoformat(text).replace(tzinfo=TZ)
            if not _session(local):
                continue
            latest = price(row["close"])
            volume, amount = Decimal(str(row["volume"])), Decimal(str(row["amount"]))
            if (
                latest is None
                or not volume.is_finite()
                or not amount.is_finite()
                or volume < 0
                or amount < 0
            ):
                raise SourceError("invalid Sina minute")
            points.append(
                {
                    "time": int(local.timestamp() * 1000),
                    "price": latest,
                    # A truncated first day has no full-session average; do not invent one.
                    "average": None,
                    "volume": float(volume),
                    "amount": float(amount),
                }
            )
        if not points:
            raise SourceError("empty Sina trading minutes")
        return points
    except SourceError:
        raise
    except Exception as exc:
        raise SourceError("invalid Sina minutes response") from exc
