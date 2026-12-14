from __future__ import annotations

import asyncio
import time
from decimal import Decimal
from functools import partial
from typing import Any, Literal

from ingest.datasource import insights as source
from ingest.datasource.errors import SourceError, SourceRateLimitedError
from ingest.datasource.fetch import call_with_retry
from ingest.datasource.symbols import split_symbol
from ingest.services.live import _cached, _cooldowns
from shared.timeouts import MARKET_SOURCE_SECONDS

FLOW_ATTEMPT_SECONDS = MARKET_SOURCE_SECONDS
FLOW_TOTAL_SECONDS = MARKET_SOURCE_SECONDS
SECTOR_BUDGET_SECONDS = MARKET_SOURCE_SECONDS
FLOW_COOLDOWN_SECONDS = 300
FLOW_COOLDOWN_KEY = "research:stock-flows:eastmoney"


async def sectors() -> list[dict[str, Any]]:
    return await _cached("research:sectors", source.sectors, ttl=300)


async def sector_prices(code: str) -> list[dict[str, Any]]:
    return await _cached(f"research:sector:{code}", lambda: source.sector_prices(code), ttl=300)


async def flows(symbol: str) -> list[dict[str, Any]]:
    async def load() -> list[dict[str, Any]]:
        if _cooldowns.get(FLOW_COOLDOWN_KEY, 0) > time.monotonic():
            raise SourceRateLimitedError("stock fund flow rate limited")
        try:
            return await call_with_retry(
                lambda: source.stock_flows(symbol),
                timeout=FLOW_ATTEMPT_SECONDS,
                retries=1,
                label="stock fund flow",
            )
        except SourceRateLimitedError:
            _cooldowns[FLOW_COOLDOWN_KEY] = time.monotonic() + FLOW_COOLDOWN_SECONDS
            raise

    return await _cached(f"research:flows:{symbol}", list, ttl=300, async_fetch=load)


async def sector_flow(symbol: str) -> dict[str, Any] | None:
    name, ranks, boards = await asyncio.gather(
        _cached(f"research:industry:{symbol}", lambda: source.industry(symbol), ttl=3600),
        _cached("research:sector-flows", source.sector_flow_ranks, ttl=300),
        sectors(),
    )
    if name is None:
        return None
    row = next((item for item in ranks if item["name"] == name), None)
    board = next((item for item in boards if item["name"] == name), None)
    if row is None:
        return {
            "name": name,
            "netAmount": None,
            "netRatio": None,
            "changePct": None,
            "rank": None,
            "total": len(boards),
            "points": [],
        }
    try:
        points = await _cached(
            f"research:sector-history:{name}", lambda: source.sector_flow_history(name), ttl=300
        )
    except SourceError:
        points = []
    return {
        **row,
        "rank": boards.index(board) + 1 if board else None,
        "total": len(boards),
        "points": points,
    }


async def fund_flow(symbol: str, include_sector: bool = True) -> dict[str, Any]:
    async def optional_sector() -> dict[str, Any] | None:
        if not include_sector:
            return None
        return await asyncio.wait_for(sector_flow(symbol), SECTOR_BUDGET_SECONDS)

    points, sector = await asyncio.gather(
        asyncio.wait_for(flows(symbol), FLOW_TOTAL_SECONDS),
        optional_sector(),
        return_exceptions=True,
    )
    errors = []
    if isinstance(points, BaseException):
        if not isinstance(points, (SourceError, TimeoutError)):
            raise points
        error = (
            "个股资金流数据源暂时限流，请稍后重试"
            if isinstance(points, SourceRateLimitedError)
            else "个股资金流暂不可用"
        )
        if not include_sector:
            if isinstance(points, SourceRateLimitedError):
                raise points
            raise SourceError("stock fund flow unavailable") from points
        points = []
        errors.append(error)
    if isinstance(sector, BaseException):
        if not isinstance(sector, (SourceError, TimeoutError)):
            raise sector
        sector = None
        errors.append("行业资金流暂不可用")
    if len(errors) == 2:
        raise SourceError("fund sources unavailable")
    windows = []
    for size in (1, 5, 20):
        available = len(points) >= size
        total = sum((Decimal(str(p["value"])) for p in points[-size:]), Decimal(0))
        windows.append(
            {
                "days": size,
                "netAmount": float(total) if available else None,
                "netRatio": points[-1]["ratio"] if size == 1 and available else None,
            }
        )
    return {
        "symbol": symbol,
        "date": points[-1]["date"] if points else None,
        "points": points[-20:],
        "windows": windows,
        "sector": sector,
        "errors": errors,
    }


async def table(
    symbol: str, kind: Literal["leaderboard", "margin", "financials"]
) -> dict[str, Any]:
    code, exchange = split_symbol(symbol)
    if kind == "leaderboard":
        rows = await _cached("research:leaderboard", source.leaderboard, ttl=900)
        rows = sorted([r for r in rows if r["code"] == code], key=lambda r: r["date"], reverse=True)
    elif kind == "financials":
        rows = await _cached(
            f"research:financials:{symbol}", lambda: source.financials(symbol), ttl=3600
        )
    else:
        # Use a source-reported trading date, including holidays; never assume a weekday traded.
        history = await flows(symbol)
        rows = []
        for trade_date in [p["date"] for p in history[-3:]][::-1]:
            disclosure = await _cached(
                f"research:margin:{exchange}:{trade_date}",
                partial(source.margin, exchange, trade_date),
                ttl=3600,
            )
            rows = [r for r in disclosure if r["code"] == code]
            if rows:
                break
    return {"symbol": symbol, "items": rows[:20]}
