"""Deterministic market scan; partial coverage is always disclosed."""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from psycopg.errors import QueryCanceled

from ingest.store import market
from ingest.store import screening as store
from shared.db import Pool
from shared.market_types import Bar
from shared.strategy_rules import Definition, evaluate_definition, required_samples
from shared.timeouts import MARKET_SOURCE_SECONDS


def assess_candidate(
    definition: Definition, rows: list[dict[str, Any]], expected: date, days: list[date]
) -> tuple[dict[str, Any] | None, str]:
    needed = required_samples(definition)
    if not rows or rows[-1]["trade_date"] != expected:
        return None, "missing"
    if len(rows) < needed or [r["trade_date"] for r in rows[-needed:]] != days[-needed:]:
        return None, "insufficient"
    if any(row["volume"] <= 0 for row in rows):
        return None, "insufficient"
    latest_factor = rows[-1]["factor"]
    if definition.adjust == "qfq" and any(row["factor"] is None for row in rows):
        return None, "unadjusted"
    bars = []
    for row in rows:
        ratio = latest_factor / row["factor"] if definition.adjust == "qfq" else Decimal(1)
        bars.append(
            Bar(
                row["trade_date"],
                float(row["open"] * ratio),
                float(row["high"] * ratio),
                float(row["low"] * ratio),
                float(row["close"] * ratio),
                float(row["volume"]),
                adjusted=definition.adjust == "qfq",
            )
        )
    result = evaluate_definition(definition, bars)
    if result["value"] is None or (definition.factors and result["factorScore"] is None):
        return None, "insufficient"
    window = definition.selection.window if definition.selection else 20
    previous = rows[-window - 1]["close"] if len(rows) > window else None
    last_close = rows[-1]["close"]
    if previous and definition.adjust == "qfq":
        previous *= latest_factor / rows[-window - 1]["factor"]
    score = (last_close / previous - 1) * 100 if previous and previous > 0 else None
    if definition.selection and definition.selection.metric == "factor_score":
        score = Decimal(result["factorScore"])
    if definition.selection and score is None:
        return None, "insufficient"
    return {
        **result,
        "dataDate": str(expected),
        "missing": [],
        "score": str(score) if score is not None else None,
        "source": "ingest缓存日线 / 确定性筛选",
    }, "eligible"


async def screen(pool: Pool, definition: Definition, day: date) -> dict[str, Any]:
    expected = await market.last_trade_day_on_or_before(pool, day)
    universe = await store.universe(pool)
    total = len(universe)
    counts: dict[str, Any] = {
        "total": total,
        "scanned": 0,
        "eligible": 0,
        "matched": 0,
        "missing": 0,
        "insufficient": 0,
        "unadjusted": 0,
        "timedOut": False,
    }
    if not expected:
        return {
            "items": [],
            "coverage": counts,
            "dataDate": None,
            "outcome": "insufficient_data",
            "summary": "交易日期缺失，无法筛选",
            "symbols": [],
        }
    needed = required_samples(definition)
    days = await market.trade_days_between(pool, expected - timedelta(days=730), expected)
    if len(days) < needed:
        return {
            "items": [],
            "coverage": counts,
            "dataDate": str(expected),
            "outcome": "insufficient_data",
            "summary": "交易日历样本不足，无法筛选",
            "symbols": [],
        }
    selected: list[dict[str, Any]] = []
    deadline = time.monotonic() + MARKET_SOURCE_SECONDS - 1
    for start in range(0, total, 200):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            counts["timedOut"] = True
            break
        stocks = universe[start : start + 200]
        try:
            rows = await asyncio.wait_for(
                store.batch(
                    pool,
                    [s["symbol"] for s in stocks],
                    expected,
                    needed,
                    definition.adjust == "qfq",
                ),
                remaining,
            )
        except (TimeoutError, QueryCanceled):
            counts["timedOut"] = True
            break
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            grouped[row["symbol"]].append(row)

        def calculate(
            stocks: list[dict[str, Any]], grouped: dict[str, list[dict[str, Any]]]
        ) -> tuple[list[dict[str, Any]], list[str]]:
            matches, reasons = [], []
            for stock in stocks:
                result, reason = assess_candidate(
                    definition, grouped[stock["symbol"]], expected, days
                )
                reasons.append(reason)
                if result is not None and result["value"]:
                    matches.append({**stock, **result})
            return matches, reasons

        matches, reasons = await asyncio.to_thread(calculate, stocks, grouped)
        counts["scanned"] += len(stocks)
        for reason in reasons:
            counts[reason] += 1
        counts["matched"] += len(matches)
        selected.extend(matches)
    selected.sort(key=lambda item: (-Decimal(item["score"] or "0"), item["symbol"]))
    selected = selected[: definition.selection.top if definition.selection else 5]
    for rank, item in enumerate(selected, 1):
        item["rank"] = rank
    complete = counts["eligible"] == total and not counts["timedOut"] and total > 0
    outcome = "triggered" if selected else "not_triggered" if complete else "insufficient_data"
    summary = f"{'全市场' if complete else '已覆盖标的'}筛选完成，"
    summary += f"符合条件{counts['matched']}只，选出{len(selected)}只"
    if not complete:
        summary += f"；数据覆盖{counts['eligible']}/{total}只"
    return {
        "items": selected,
        "coverage": counts,
        "dataDate": str(expected),
        "outcome": outcome,
        "summary": summary,
        "adjust": definition.adjust,
        "rankingScope": "market" if complete else "covered",
        "symbols": [item["symbol"] for item in selected],
    }
