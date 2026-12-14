from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Literal

from ingest.datasource.errors import SourceError
from ingest.services import sync
from ingest.store import market
from ingest.timeutil import BACKFILL_START, today_shanghai
from shared.db import Pool

log = logging.getLogger(__name__)

JobName = Literal["daily", "backfill"]
CALENDAR_AHEAD_DAYS = 60


class Jobs:
    def __init__(self, pool: Pool, concurrency: int) -> None:
        self._pool = pool
        self._concurrency = concurrency
        self._tasks: dict[JobName, asyncio.Task[dict[str, int]]] = {}

    def running(self) -> list[JobName]:
        return [name for name, task in self._tasks.items() if not task.done()]

    def start(self, name: JobName) -> bool:
        if name in self.running():
            return False
        self._tasks[name] = asyncio.create_task(self._run(name), name=f"ingest-{name}")
        return True

    async def stop(self) -> None:
        pending = [task for task in self._tasks.values() if not task.done()]
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    async def _run(self, name: JobName) -> dict[str, int]:
        try:
            if name == "daily":
                return await run_daily(self._pool, self._concurrency)
            return await run_backfill(self._pool, self._concurrency)
        except Exception:
            log.exception("job %s failed", name)
            return {}


async def run_daily(pool: Pool, concurrency: int) -> dict[str, int]:
    today = today_shanghai()
    await _refresh_calendar(pool, today)
    if not await _is_trading_day(pool, today):
        log.info("%s is not a trading day, daily sync skipped", today)
        return {}
    await _refresh_stock_list(pool)
    symbols = [stock.symbol for stock in await market.list_stocks(pool)]
    return await _sync_all(pool, symbols, "daily_incr", concurrency)


async def run_backfill(pool: Pool, concurrency: int) -> dict[str, int]:
    await _refresh_stock_list(pool)
    symbols = [stock.symbol for stock in await market.list_stocks(pool)]
    return await _sync_all(pool, symbols, "backfill", concurrency)


async def _refresh_calendar(pool: Pool, today: date) -> None:
    try:
        await sync.sync_calendar(pool, BACKFILL_START, today + timedelta(days=CALENDAR_AHEAD_DAYS))
    except SourceError as exc:
        log.warning("trade calendar refresh failed, using stored calendar: %s", exc)


async def _refresh_stock_list(pool: Pool) -> None:
    try:
        await sync.sync_stock_list(pool)
    except SourceError as exc:
        log.warning("stock list refresh failed, using stored list: %s", exc)


async def _is_trading_day(pool: Pool, day: date) -> bool:
    known = await market.is_open_day(pool, day)
    if known is None:
        log.warning("trade calendar has no entry for %s, using weekday rule", day)
        return day.weekday() < 5
    return known


async def _sync_all(
    pool: Pool,
    symbols: list[str],
    job_type: Literal["daily_incr", "backfill"],
    concurrency: int,
) -> dict[str, int]:
    gate = asyncio.Semaphore(concurrency)

    async def one(symbol: str) -> str:
        async with gate:
            try:
                # Market-wide strategy coverage depends on current daily bars. Weekly/monthly
                # history and adjustment factors are fetched on demand; providers rate-limit
                # those endpoints much more aggressively and must not hold up daily coverage.
                await sync.sync_symbol(
                    pool,
                    symbol,
                    job_type,
                    periods=("day",),
                    include_factors=False,
                )
                return "ok"
            except sync.SymbolBusyError:
                return "busy"
            except Exception:
                log.exception("%s sync failed for %s", job_type, symbol)
                return "failed"

    outcomes = await asyncio.gather(*(one(symbol) for symbol in symbols))
    summary = {key: outcomes.count(key) for key in ("ok", "busy", "failed")}
    log.info("%s finished: %s", job_type, summary)
    return summary
