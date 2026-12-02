"""Build citable numeric observations; absent data is never interpreted as zero."""

from __future__ import annotations

import math
import re
from contextlib import suppress
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from agent.graph.rules import Evidence
from agent.tools.indicators import Bar, amplitude, macd, moving_average, rsi, volume_ratio


def technical(symbol: str, bars: list[Bar], evidence_id: str) -> Evidence:
    last = bars[-1]
    values: dict[str, float] = {"sample_count": float(len(bars))}
    parts = [
        f"{symbol} 日线，截至 {last.trade_date}，"
        f"{'前复权' if last.adjusted else '不复权'}口径，共 {len(bars)} 根"
    ]

    def add(key: str, label: str, value: float | None, unit: str = "") -> None:
        if value is not None and math.isfinite(value):
            values[key] = round(value, 4)
            parts.append(f"{label} {values[key]}{unit}")

    add("open", "开盘", last.open)
    add("high", "最高", last.high)
    add("low", "最低", last.low)
    add("close", "收盘", last.close)
    add("volume", "成交量", last.volume, " 股")
    add("amount", "成交额", last.amount, " 元")
    if len(bars) > 1 and bars[-2].close > 0:
        add("previous_close", "前收盘", bars[-2].close)
        add("change_pct", "日涨跌幅", (last.close / bars[-2].close - 1) * 100, "%")
    for window in (5, 10, 20, 60):
        add(f"ma{window}", f"MA{window}", moving_average(bars, window))
    add("rsi14", "RSI14", rsi(bars))
    add("volume_ratio5", "当日成交量/前五个交易日平均成交量（非实时量比）", volume_ratio(bars))
    value = amplitude(bars)
    add("amplitude", "日振幅", value * 100 if value is not None else None, "%")
    result = macd(bars)
    if result is not None:
        for key, val in zip(("DIF", "DEA", "MACD柱"), result, strict=True):
            add(key, key, val)
    missing = [f"MA{window}" for window in (5, 10, 20, 60) if len(bars) < window]
    if len(bars) < 15:
        missing.append("RSI14")
    if len(bars) < 35:
        missing.append("MACD")
    if missing:
        parts.append("样本不足，无法计算：" + "、".join(missing))
    return Evidence(evidence_id, "price", "；".join(parts), "日线技术指标", last.trade_date, values)


def snapshot(symbol: str, kind: str, data: dict[str, Any], evidence_id: str) -> Evidence | None:
    values: dict[str, float] = {}
    parts = [symbol]

    def add(key: str, label: str, raw: object, unit: str = "") -> None:
        if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw):
            values[key] = round(float(raw), 4)
            parts.append(f"{label} {values[key]}{unit}")

    published = None
    if kind == "quote":
        parts.append("最新报价，不复权口径；抓取时间不是交易所时间")
        for key, label in {
            "price": "最新价",
            "previousClose": "昨收",
            "open": "今开",
            "high": "最高",
            "low": "最低",
            "changePct": "涨跌幅",
            "volume": "成交量（股）",
            "amount": "成交额（元）",
        }.items():
            add(key, label, data.get(key))
        for side, label in (("bids", "买"), ("asks", "卖")):
            for level in data.get(side, []):
                number = level.get("level")
                add(f"{side}{number}_price", f"{label}{number}价", level.get("price"))
                add(f"{side}{number}_volume", f"{label}{number}量（股）", level.get("volume"))
    elif kind == "intraday":
        points = data.get("points", [])
        if not points:
            return None
        latest = points[-1]
        timestamp = latest.get("time")
        if isinstance(timestamp, (int, float)):
            local = datetime.fromtimestamp(timestamp / 1000, ZoneInfo("Asia/Shanghai"))
            published = local.date()
            parts.append(f"分时最新采样时间 {local.isoformat()}，不复权口径")
        add("minute_price", "分时价格", latest.get("price"))
        add("minute_average", "日内均价", latest.get("average"))
    elif kind == "flows":
        with suppress(ValueError):
            published = date.fromisoformat(str(data.get("date")))
        parts.append(f"个股资金流，日期 {data.get('date') or '未提供'}；正值流入、负值流出")
        for window in data.get("windows", []):
            days = window.get("days")
            add(f"net{days}", f"{days}日净流入（元）", window.get("netAmount"))
            add(f"ratio{days}", f"{days}日净流入占比（%）", window.get("netRatio"))
    elif kind == "financials":
        rows = data.get("items", [])
        if not rows:
            return None
        row = max(rows, key=lambda item: str(item.get("date", "")))
        with suppress(ValueError):
            published = date.fromisoformat(str(row.get("date")))
        parts.append(f"财务报告期 {row.get('date') or '未提供'}，报告期不是公告日期")
        for key, label in {
            "revenue": "营业总收入（元）",
            "profit": "净利润（元）",
            "eps": "每股收益（元）",
            "roe": "净资产收益率（%）",
        }.items():
            raw = row.get(key)
            if isinstance(raw, str):
                match = re.fullmatch(r"(-?\d+(?:\.\d+)?)(亿|万|元|%)?", raw.strip())
                if match:
                    multiplier = {"亿": 100000000, "万": 10000}.get(match[2], 1)
                    add(key, label, float(Decimal(match[1]) * multiplier))
            else:
                add(key, label, raw)
    if not values:
        return None
    labels = {
        "quote": "实时报价",
        "intraday": "分时行情",
        "flows": "个股资金流",
        "financials": "财务披露",
    }
    provider = data.get("source")
    source = labels[kind] + (f"（{provider}）" if provider else "")
    return Evidence(
        evidence_id,
        "price" if kind in {"quote", "intraday"} else "concept",
        "；".join(parts),
        source,
        published,
        values,
    )
