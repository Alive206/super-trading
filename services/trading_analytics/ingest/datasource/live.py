"""AkShare intraday/quote adapters. Prices are unadjusted; volume is in shares."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

import akshare as ak

from ingest.datasource.errors import SourceError
from ingest.datasource.symbols import em_code
from ingest.timeutil import TZ


def number(value: object) -> float | None:
    try:
        result = float(str(value))
    except (ValueError, TypeError):
        return None
    return result if math.isfinite(result) else None


def price(value: object) -> float | None:
    result = number(value)
    return result if result is not None and result > 0 else None


def minutes(symbol: str) -> list[dict[str, Any]]:
    try:
        frame = ak.stock_zh_a_hist_min_em(symbol=em_code(symbol), period="1", adjust="")
        points: dict[int, dict[str, Any]] = {}
        for row in frame.to_dict("records"):
            local = datetime.fromisoformat(str(row["时间"])).replace(tzinfo=TZ)
            minute = local.hour * 60 + local.minute
            if not (570 <= minute <= 690 or 780 <= minute <= 900):
                continue
            close = price(row["收盘"])
            volume, amount = number(row["成交量"]), number(row["成交额"])
            if close is None or volume is None or amount is None or volume < 0 or amount < 0:
                continue
            timestamp = int(local.timestamp() * 1000)
            points[timestamp] = {
                "time": timestamp,
                "price": close,
                "average": price(row["均价"]),
                "volume": volume * 100,  # EastMoney minutes use lots of 100 shares.
                "amount": amount,
            }
        return [points[t] for t in sorted(points)]
    except Exception as exc:
        raise SourceError(f"akshare intraday {symbol} failed") from exc


def quote(symbol: str) -> dict[str, Any]:
    try:
        frame = ak.stock_bid_ask_em(symbol=em_code(symbol))
        values = dict(zip(frame["item"], frame["value"], strict=True))
        if not values:
            raise SourceError("empty quote")

        def levels(side: str) -> list[dict[str, Any]]:
            return [
                {
                    "level": level,
                    "price": price(values.get(f"{side}_{level}")),
                    # AkShare has already converted depth volume to shares.
                    "volume": number(values.get(f"{side}_{level}_vol")),
                }
                for level in range(1, 6)
            ]

        volume = number(values.get("总手"))
        return {
            "symbol": symbol,
            "price": price(values.get("最新")),
            "previousClose": price(values.get("昨收")),
            "open": price(values.get("今开")),
            "high": price(values.get("最高")),
            "low": price(values.get("最低")),
            "change": number(values.get("涨跌")),
            "changePct": number(values.get("涨幅")),
            "volume": volume * 100 if volume is not None else None,
            "amount": number(values.get("金额")),
            "average": price(values.get("均价")),
            "turnoverRate": number(values.get("换手")),
            "volumeRatio": number(values.get("量比")),
            "pe": None,
            "marketCap": None,
            "floatMarketCap": None,
            "bids": levels("buy"),
            "asks": levels("sell"),
            # This is retrieval time, not an exchange tick timestamp.
            "fetchedAt": int(datetime.now(TZ).timestamp() * 1000),
            "source": "akshare/eastmoney",
        }
    except Exception as exc:
        raise SourceError(f"akshare quote {symbol} failed") from exc


def indices() -> list[dict[str, Any]]:
    try:
        frame = ak.stock_zh_index_spot_em(symbol="沪深重要指数")
        rows = {str(row["代码"]): row for row in frame.to_dict("records")}
        items = []
        for code, symbol, name in (
            ("000001", "000001.SH", "上证指数"),
            ("399001", "399001.SZ", "深证成指"),
            ("399006", "399006.SZ", "创业板指"),
        ):
            row = rows.get(code, {})
            items.append(
                {
                    "symbol": symbol,
                    "name": name,
                    "price": price(row.get("最新价")),
                    "changePct": number(row.get("涨跌幅")),
                }
            )
        if all(item["price"] is None for item in items):
            raise SourceError("empty indices")
        return items
    except Exception as exc:
        raise SourceError("akshare indices failed") from exc
