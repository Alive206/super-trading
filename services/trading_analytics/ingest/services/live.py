from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from datetime import date, datetime
from typing import Any, TypeVar, cast

from ingest.datasource import live, public_live
from ingest.datasource.errors import SourceError
from ingest.datasource.fetch import call_with_retry
from ingest.timeutil import TZ
from shared.timeouts import MARKET_SOURCE_SECONDS

T = TypeVar("T")
_cache: OrderedDict[str, tuple[float, object]] = OrderedDict()
_inflight: dict[str, asyncio.Task[Any]] = {}
_MAX_ENTRIES = 256
CACHE_SECONDS = 15
log = logging.getLogger(__name__)
_cooldowns: dict[str, float] = {}
SOURCE_COOLDOWN_SECONDS = 300


async def _select(scope: str, providers: list[tuple[str, Callable[[], T]]]) -> tuple[T, str]:
    for name, fetch in providers:
        key = f"{scope}:{name}"
        if _cooldowns.get(key, 0) > time.monotonic():
            continue
        try:
            value = await call_with_retry(
                fetch, timeout=MARKET_SOURCE_SECONDS, retries=0, label=name
            )
            if not value:
                raise SourceError("empty market response")
            return value, name
        except (SourceError, TimeoutError):
            _cooldowns[key] = time.monotonic() + SOURCE_COOLDOWN_SECONDS
            log.warning(
                "market source %s unavailable; cooling down for %ss", key, SOURCE_COOLDOWN_SECONDS
            )
    raise SourceError("all market sources unavailable or cooling down")


async def _cached(
    key: str,
    fetch: Callable[[], T],
    ttl: float = CACHE_SECONDS,
    *,
    async_fetch: Callable[[], Awaitable[T]] | None = None,
) -> T:
    entry = _cache.get(key)
    if entry is not None and entry[0] > time.monotonic():
        _cache.move_to_end(key)
        return cast(T, entry[1])

    async def load() -> T:
        try:
            try:
                async with asyncio.timeout(MARKET_SOURCE_SECONDS):
                    value = (
                        await async_fetch()
                        if async_fetch is not None
                        else await call_with_retry(fetch, retries=1, label=key)
                    )
            except TimeoutError as exc:
                raise SourceError("market data query timed out") from exc
            _cache[key] = (time.monotonic() + ttl, value)
            _cache.move_to_end(key)
            while len(_cache) > _MAX_ENTRIES:
                _cache.popitem(last=False)
            return value
        finally:
            _inflight.pop(key, None)

    if key not in _inflight:
        _inflight[key] = asyncio.create_task(load())
    # A disconnected browser must not cancel a fetch shared by other requests.
    return cast(T, await asyncio.shield(_inflight[key]))


async def intraday(symbol: str, trade_date: date | None = None) -> dict[str, Any]:
    async def fetch() -> dict[str, Any]:
        points, source = await _select(
            f"minutes:{symbol}",
            [
                ("tencent", lambda: public_live.tencent_minutes(symbol)),
                ("sina", lambda: public_live.sina_minutes(symbol)),
                ("akshare/eastmoney", lambda: live.minutes(symbol)),
            ]
        )
        return {"points": points, "source": source}

    result: dict[str, Any] = await _cached(f"minutes:{symbol}", dict, async_fetch=fetch)
    points = result["points"]
    dates = sorted({datetime.fromtimestamp(p["time"] / 1000, TZ).date() for p in points})
    selected = trade_date or (dates[-1] if dates else None)
    return {
        "symbol": symbol,
        "date": selected.isoformat() if selected else None,
        "availableDates": [d.isoformat() for d in dates],
        "points": [
            p for p in points if datetime.fromtimestamp(p["time"] / 1000, TZ).date() == selected
        ],
        "source": result["source"],
    }


async def quote(symbol: str) -> dict[str, Any]:
    async def fetch() -> dict[str, Any]:
        data, _ = await _select(
            f"quote:{symbol}",
            [
                ("tencent", lambda: public_live.tencent_quote(symbol)),
                ("sina", lambda: public_live.sina_quote(symbol)),
                ("akshare/eastmoney", lambda: live.quote(symbol)),
            ]
        )
        return data

    return await _cached(f"quote:{symbol}", dict, async_fetch=fetch)


async def indices() -> list[dict[str, Any]]:
    async def fetch() -> list[dict[str, Any]]:
        data, _ = await _select(
            "indices",
            [
                ("tencent", public_live.tencent_indices),
                ("sina", public_live.sina_indices),
                ("akshare/eastmoney", live.indices),
            ]
        )
        return data

    return await _cached("indices", list, async_fetch=fetch)
