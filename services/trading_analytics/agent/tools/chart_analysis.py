"""Bounded technical research tools. Geometry never enters a graph checkpoint.

All series and annotations are derived from the same bars. The renderer consumes these
series directly instead of recalculating indicators with a different warm-up convention.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from agent.tools.indicators import Bar

IndicatorName = Literal["MA", "EMA", "BOLL", "MACD", "RSI", "KDJ", "WR", "CCI", "ATR", "OBV", "VOL"]
DrawingName = Literal["fibonacci", "support_resistance", "trend", "range"]


class AnalysisRequest(BaseModel):
    """选择适合问题和行情情景的指标及绘图；所有数值由工具计算。"""

    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(pattern=r"^\d{6}\.(SH|SZ|BJ)$")
    scenario: str = Field(min_length=1, max_length=160, description="需要检验的行情情景")
    thesis: str = Field(min_length=1, max_length=240, description="待验证论点，不写未经计算的价格")
    reason: str = Field(
        min_length=1, max_length=240, description="为什么选择这些指标，它们各验证什么"
    )
    indicators: list[IndicatorName] = Field(min_length=1, max_length=5)
    drawings: list[DrawingName] = Field(default_factory=list, max_length=4)
    lookback: int = Field(default=60, ge=20, le=240, description="分析区间的K线根数")


def ema(values: Sequence[float], period: int) -> list[float]:
    if not values:
        return []
    result = [values[0]]
    for value in values[1:]:
        result.append(result[-1] + (value - result[-1]) * 2 / (period + 1))
    return result


def sma(values: Sequence[float], period: int) -> list[float | None]:
    return [
        None if i < period - 1 else sum(values[i - period + 1 : i + 1]) / period
        for i in range(len(values))
    ]


def indicator_series(bars: Sequence[Bar], name: IndicatorName) -> list[dict[str, Any]]:
    closes = [b.close for b in bars]
    n = len(bars)

    def series(
        label: str, values: Sequence[float | None], pane: str = "oscillator", kind: str = "line"
    ) -> dict[str, Any]:
        return {"name": label, "values": list(values), "pane": pane, "kind": kind}

    if name in {"MA", "EMA"}:
        return [
            series(
                f"{name}{p}",
                sma(closes, p)
                if name == "MA"
                else [v if i >= p - 1 else None for i, v in enumerate(ema(closes, p))],
                "price",
            )
            for p in (5, 10, 20, 60)
        ]
    if name == "BOLL":
        mid = sma(closes, 20)
        std = [
            None if m is None else math.sqrt(sum((v - m) ** 2 for v in closes[i - 19 : i + 1]) / 20)
            for i, m in enumerate(mid)
        ]
        return [
            series("BOLL MID", mid, "price"),
            series(
                "BOLL UPPER",
                [None if m is None else m + 2 * float(std[i] or 0) for i, m in enumerate(mid)],
                "price",
            ),
            series(
                "BOLL LOWER",
                [None if m is None else m - 2 * float(std[i] or 0) for i, m in enumerate(mid)],
                "price",
            ),
        ]
    if name == "MACD":
        dif = [f - s for f, s in zip(ema(closes, 12), ema(closes, 26), strict=True)]
        dea = ema(dif, 9)

        def mask(values: Sequence[float]) -> list[float | None]:
            return [v if i >= 34 else None for i, v in enumerate(values)]

        return [
            series("DIF", mask(dif)),
            series("DEA", mask(dea)),
            series("MACD", mask([2 * (d - s) for d, s in zip(dif, dea, strict=True)]), kind="bar"),
        ]
    if name == "RSI":
        out: list[dict[str, Any]] = []
        for period in (6, 12, 14):
            changes = [closes[i] - closes[i - 1] for i in range(1, n)]
            gain = loss = 0.0
            values: list[float | None] = [None] * n
            if len(changes) >= period:
                gain = sum(max(v, 0) for v in changes[:period]) / period
                loss = sum(max(-v, 0) for v in changes[:period]) / period
                for i in range(period, n):
                    if i > period:
                        gain = (gain * (period - 1) + max(changes[i - 1], 0)) / period
                        loss = (loss * (period - 1) + max(-changes[i - 1], 0)) / period
                    values[i] = 100 - 100 / (1 + gain / loss) if loss else (100 if gain else 50)
            out.append(series(f"RSI{period}", values))
        return out
    if name in {"KDJ", "WR", "CCI"}:
        k = d = 50.0
        ks: list[float | None] = []
        ds: list[float | None] = []
        js: list[float | None] = []
        values = []
        period = 14 if name == "CCI" else 9
        for i, bar in enumerate(bars):
            window = bars[max(0, i - period + 1) : i + 1]
            high, low = max(b.high for b in window), min(b.low for b in window)
            rsv = (bar.close - low) / (high - low) * 100 if high != low else 50
            k, d = k * 2 / 3 + rsv / 3, d * 2 / 3 + (k * 2 / 3 + rsv / 3) / 3
            ks.append(k if i >= 8 else None)
            ds.append(d if i >= 8 else None)
            js.append(3 * k - 2 * d if i >= 8 else None)
            typicals = [(b.high + b.low + b.close) / 3 for b in window]
            mean = sum(typicals) / len(typicals)
            deviation = sum(abs(v - mean) for v in typicals) / len(typicals)
            value = (
                ((bar.close - high) / (high - low) * 100 if high != low else -50)
                if name == "WR"
                else ((typicals[-1] - mean) / (0.015 * deviation) if deviation else 0)
            )
            values.append(value if i >= period - 1 else None)
        return (
            [series("K", ks), series("D", ds), series("J", js)]
            if name == "KDJ"
            else [series(name, values)]
        )
    if name == "ATR":
        tr = [
            max(b.high - b.low, abs(b.high - bars[i - 1].close), abs(b.low - bars[i - 1].close))
            if i
            else b.high - b.low
            for i, b in enumerate(bars)
        ]
        values = [None] * n
        if n >= 14:
            previous = sum(tr[:14]) / 14
            values[13] = previous
            for i in range(14, n):
                previous = (previous * 13 + tr[i]) / 14
                values[i] = previous
        return [series("ATR14", values)]
    if name == "OBV":
        obv = [0.0]
        for i in range(1, n):
            change = 1 if closes[i] > closes[i - 1] else -1 if closes[i] < closes[i - 1] else 0
            obv.append(obv[-1] + change * bars[i].volume)
        return [series("OBV(股)", obv)]
    volumes = [b.volume for b in bars]
    return [
        series("VOL(股)", volumes, "volume", "bar"),
        series("VOL MA5", sma(volumes, 5), "volume"),
        series("VOL MA10", sma(volumes, 10), "volume"),
    ]


def timestamp(bar: Bar) -> int:
    return int(
        datetime.combine(bar.trade_date, datetime.min.time(), ZoneInfo("Asia/Shanghai")).timestamp()
        * 1000
    )


def build_artifact(
    bars: Sequence[Bar], request: AnalysisRequest, artifact_id: str
) -> dict[str, Any]:
    if len(bars) < 2:
        raise ValueError("至少需要两根K线")
    if any(not math.isfinite(v) for b in bars for v in (b.open, b.high, b.low, b.close, b.volume)):
        raise ValueError("行情含有无效数值")
    if len({b.adjusted for b in bars}) > 1:
        raise ValueError("行情复权口径不一致")
    window = list(bars[-request.lookback :])
    offset = len(bars) - len(window)
    lines: list[dict[str, Any]] = []
    observations: list[str] = []
    numbers: dict[str, float] = {}
    missing: list[str] = []
    for name in dict.fromkeys(request.indicators):
        for line in indicator_series(bars, name):
            values = line["values"]
            line["values"] = values[offset:]
            line["group"] = name
            lines.append(line)
            last = values[-1]
            if last is None:
                missing.append(line["name"])
            else:
                label = line["name"]
                numbers[label] = round(last, 4)
                previous = next((v for v in reversed(values[:-1]) if v is not None), None)
                direction = (
                    "上升"
                    if previous is not None and last > previous
                    else "下降"
                    if previous is not None and last < previous
                    else "持平"
                )
                observations.append(f"{label}={last:.4f}，较上根{direction}")

    drawings: list[dict[str, Any]] = []

    def point(index: int, value: float) -> dict[str, Any]:
        return {"timestamp": timestamp(window[index]), "value": value}

    lo = min(range(len(window)), key=lambda i: window[i].low)
    hi = max(range(len(window)), key=lambda i: window[i].high)
    low, high = window[lo].low, window[hi].high
    latest = window[-1].close
    numbers["工具区间最新收盘"] = latest
    observations.append(f"工具区间最新收盘 {latest:.4f} 元")
    by_name = {line["name"]: line["values"] for line in lines}
    for left, right in (("MA5", "MA20"), ("EMA5", "EMA20"), ("DIF", "DEA"), ("K", "D")):
        a, b = by_name.get(left), by_name.get(right)
        if a and b and a[-1] is not None and b[-1] is not None:
            relation = "高于" if a[-1] > b[-1] else "低于" if a[-1] < b[-1] else "等于"
            observations.append(f"最新 {left} {relation} {right}")
            if len(a) > 1 and a[-2] is not None and b[-2] is not None:
                if a[-2] <= b[-2] and a[-1] > b[-1]:
                    observations.append(f"本根 {left} 上穿 {right}，单次交叉需要后续确认")
                elif a[-2] >= b[-2] and a[-1] < b[-1]:
                    observations.append(f"本根 {left} 下穿 {right}，单次交叉需要后续确认")
    for label in ("BOLL MID", "BOLL UPPER", "BOLL LOWER"):
        band = by_name.get(label)
        if band and band[-1] is not None:
            relation = "高于" if latest > band[-1] else "低于" if latest < band[-1] else "等于"
            observations.append(f"最新收盘 {relation} {label}")
    for drawing in dict.fromkeys(request.drawings):
        if drawing == "fibonacci":
            if hi == lo or high <= low:
                missing.append("斐波那契：区间高低点无法构成有序波段")
                continue
            start, end = (lo, hi) if lo < hi else (hi, lo)
            first = low if start == lo else high
            last = high if end == hi else low
            levels = [
                {"ratio": r, "value": round(last + (first - last) * r, 4)}
                for r in (0, 0.236, 0.382, 0.5, 0.618, 0.786, 1, 1.618)
            ]
            drawings.append(
                {
                    "name": "stFibonacci",
                    "points": [point(start, first), point(end, last)],
                    "levels": levels,
                }
            )
            for level in levels:
                ratio, value = level["ratio"], level["value"]
                numbers[f"fib_{ratio}"] = value
                numbers[f"ratio_{ratio}"] = ratio
                numbers[f"ratio_pct_{ratio}"] = round(ratio * 100, 4)
                observations.append(f"回撤比例 {ratio} 对应 {value:.4f} 元")
            observations.append(
                "斐波那契锚点为所选区间绝对高低点，按日期排序；"
                "0为终点、1为起点，属于候选波段，不等同于确认拐点或有效支撑"
            )
        elif drawing == "support_resistance":
            for label, value in (("区间低点候选支撑", low), ("区间高点候选阻力", high)):
                drawings.append({"name": "horizontalStraightLine", "points": [point(0, value)]})
                numbers[label] = value
                observations.append(f"{label} {value:.4f} 元，需结合后续触及与量价验证")
        elif drawing == "trend":
            # OLS close-price fit. Endpoints are derived, never invented by the model.
            n = len(window)
            mean = sum(b.close for b in window) / n
            center = (n - 1) / 2
            slope = sum((i - center) * (b.close - mean) for i, b in enumerate(window)) / sum(
                (i - center) ** 2 for i in range(n)
            )
            a, b = mean - slope * center, mean + slope * center
            drawings.append({"name": "segment", "points": [point(0, a), point(n - 1, b)]})
            numbers.update(
                {"拟合起价": round(a, 4), "拟合终价": round(b, 4), "每根拟合斜率": round(slope, 4)}
            )
            observations.append(
                f"收盘价线性拟合从 {a:.4f} 至 {b:.4f} 元，"
                f"每根斜率 {slope:.4f}；拟合线不等同于确认趋势支撑"
            )
        else:
            first, last = window[0].close, window[-1].close
            drawings.append(
                {"name": "stRange", "points": [point(0, first), point(len(window) - 1, last)]}
            )
            numbers["区间价差"] = round(last - first, 4)
            observations.append(f"区间收盘价差 {last - first:.4f} 元")

    return {
        "id": artifact_id,
        "symbol": request.symbol,
        "period": "day",
        "adjust": "qfq" if window[-1].adjusted else "raw",
        "scenario": request.scenario,
        "thesis": request.thesis,
        "reason": request.reason,
        "indicators": list(dict.fromkeys(request.indicators)),
        "bars": [
            {
                "date": b.trade_date.isoformat(),
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "volume": b.volume,
                "amount": b.amount or 0,
            }
            for b in window
        ],
        "series": lines,
        "drawings": drawings,
        "observations": observations,
        "numbers": numbers,
        "missing": missing,
        "renderStatus": "computed",
    }
