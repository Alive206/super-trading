"""Publish cached market snapshots to each account_center instance owning subscriptions."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable
from datetime import datetime, time
from typing import Any

import httpx
from psycopg_pool import AsyncConnectionPool

from ingest.services import live
from ingest.store.market import is_open_day
from ingest.timeutil import TZ
from shared.discovery import EtcdDiscovery

log = logging.getLogger(__name__)
SYMBOL = re.compile(r"^[0-9]{6}\.(SH|SZ|BJ)$")
PREFIX = "/internal/account/realtime"


class RealtimePublisher:
    def __init__(
        self, pool: AsyncConnectionPool[Any], discovery: EtcdDiscovery, client: httpx.AsyncClient
    ) -> None:
        self.pool, self.discovery, self.client = pool, discovery, client
        # Successful cold deliveries only; failed fetches/pushes remain retryable.
        self.delivered: set[tuple[str, str, str]] = set()
        self.cached: dict[str, dict[str, Any]] = {}
        self.cache_day = ""

    async def subscriptions(self, address: str) -> tuple[str, list[str]]:
        try:
            response = await self.client.get(f"http://{address}{PREFIX}/subscriptions")
            response.raise_for_status()
            body = response.json()
            if body.get("code") != 0:
                return address, []
            symbols = body.get("data", {}).get("symbols", [])
            return address, [s for s in symbols if isinstance(s, str) and SYMBOL.fullmatch(s)]
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            log.warning("realtime: subscription query failed for %s", address)
            return address, []

    async def snapshot(self, symbol: str) -> dict[str, Any] | None:
        async def bounded(fetch: Awaitable[dict[str, Any]]) -> dict[str, Any]:
            async with asyncio.timeout(6):
                return await fetch

        results: list[Any] = await asyncio.gather(
            bounded(live.quote(symbol)), bounded(live.intraday(symbol)), return_exceptions=True
        )
        result: dict[str, Any] = {
            "symbol": symbol,
            "updatedAt": int(datetime.now(TZ).timestamp() * 1000),
        }
        if isinstance(results[0], dict):
            result["quote"] = results[0]
        if isinstance(results[1], dict):
            result["intraday"] = results[1]
        return result if "quote" in result or "intraday" in result else None

    async def tick(self, now: datetime | None = None) -> None:
        now = (now or datetime.now(TZ)).astimezone(TZ)
        subscriptions = dict(
            await asyncio.gather(*(self.subscriptions(addr) for addr in self.discovery.addresses()))
        )
        day = now.date().isoformat()
        if day != self.cache_day:
            self.cached.clear()
            self.cache_day = day
        active = {
            (addr, symbol, day) for addr, symbols in subscriptions.items() for symbol in symbols
        }
        self.delivered.intersection_update(active)
        self.cached = {
            s: item
            for s, item in self.cached.items()
            if any(symbol == s for _, symbol, _ in active)
        }
        if not active:
            return
        try:
            async with asyncio.timeout(2):
                opened = await is_open_day(self.pool, now.date())
        except Exception:
            opened = None
        trading = opened is True and (
            time(9, 15) <= now.time() <= time(11, 35) or time(13) <= now.time() <= time(15, 5)
        )
        needed = active if trading else active - self.delivered
        semaphore = asyncio.Semaphore(3)

        async def fetch(symbol: str) -> tuple[str, dict[str, Any] | None]:
            async with semaphore:
                return symbol, await self.snapshot(symbol)

        snapshots = dict(await asyncio.gather(*(fetch(s) for s in {s for _, s, _ in needed})))
        self.cached.update({s: item for s, item in snapshots.items() if item is not None})

        async def push(address: str, symbols: list[str]) -> None:
            # Re-deliver cached cold snapshots to reconnecting clients, without taking new data.
            source = snapshots if trading else self.cached
            batch = [source[s] for s in symbols if source.get(s) is not None]
            if not batch:
                return
            try:
                for offset in range(0, len(batch), 200):
                    part = batch[offset : offset + 200]
                    response = await self.client.post(
                        f"http://{address}{PREFIX}/snapshots", json={"snapshots": part}
                    )
                    response.raise_for_status()
                    if response.json().get("code") != 0:
                        continue
                    # Partial source failures are delivered, but retried on the next cycle.
                    for item in part:
                        if item is not None and "quote" in item and "intraday" in item:
                            self.delivered.add((address, item["symbol"], day))
            except (httpx.HTTPError, ValueError):
                log.warning("realtime: snapshot delivery failed for %s", address)

        await asyncio.gather(*(push(addr, symbols) for addr, symbols in subscriptions.items()))

    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("realtime: publisher cycle failed")
            await asyncio.sleep(15)
