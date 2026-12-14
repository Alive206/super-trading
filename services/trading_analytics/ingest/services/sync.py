from __future__ import annotations

import logging
from datetime import date
from typing import Any

from psycopg import AsyncConnection

from ingest.datasource.errors import SourceError
from ingest.domain import PERIODS, Counts, JobType, Period, Source
from ingest.services import clean, sources
from ingest.store import market
from ingest.timeutil import BACKFILL_START, today_shanghai
from shared.db import Pool

log = logging.getLogger(__name__)

ERROR_LIMIT = 500


class SymbolNotFoundError(Exception):
    pass


class SymbolBusyError(Exception):
    pass


async def sync_stock_list(pool: Pool) -> Counts:
    log_id = await market.insert_sync_log(
        pool,
        job_type="stock_list",
        symbol=None,
        period=None,
        source=None,
        range_start=None,
        range_end=None,
    )
    try:
        raw, source = await sources.fetch_stocks()
        rows, dropped = clean.clean_stocks(raw)
        written = await market.upsert_stocks(pool, rows)
    except Exception as exc:
        await _finish(pool, log_id, "failed", None, Counts(), exc)
        raise
    counts = Counts(fetched=len(raw), written=written, dropped=dropped)
    await _finish(pool, log_id, "success", source, counts, None)
    return counts


async def sync_calendar(pool: Pool, start: date, end: date) -> int:
    rows = await sources.fetch_calendar(start, end)
    return await market.upsert_calendar(pool, rows)


async def sync_symbol(
    pool: Pool,
    symbol: str,
    job_type: JobType,
    *,
    periods: tuple[Period, ...] = PERIODS,
    include_factors: bool = True,
) -> Counts:
    if not await market.symbol_exists(pool, symbol):
        raise SymbolNotFoundError(symbol)
    async with pool.connection() as lock_conn:
        if not await market.try_symbol_lock(lock_conn, symbol):
            raise SymbolBusyError(symbol)
        await lock_conn.commit()
        try:
            return await _sync_locked(pool, lock_conn, symbol, job_type, periods, include_factors)
        finally:
            await market.release_symbol_lock(lock_conn, symbol)


async def _sync_locked(
    pool: Pool,
    conn: AsyncConnection[Any],
    symbol: str,
    job_type: JobType,
    periods: tuple[Period, ...] = PERIODS,
    include_factors: bool = True,
) -> Counts:
    today = today_shanghai()
    total = Counts()
    for period in periods:
        total = total + await _sync_bars(pool, conn, symbol, period, job_type, today)
    if include_factors:
        total = total + await _sync_factors(pool, conn, symbol, job_type, today)
    return total


async def _sync_bars(
    pool: Pool,
    conn: AsyncConnection[Any],
    symbol: str,
    period: Period,
    job_type: JobType,
    today: date,
) -> Counts:
    full = not await market.backfill_done(pool, symbol, period)
    last = await market.max_bar_date(pool, symbol, period)
    start = BACKFILL_START if full or last is None else last
    if start > today:
        return Counts()
    log_id = await market.insert_sync_log(
        pool,
        job_type="backfill" if full else job_type,
        symbol=symbol,
        period=period,
        source=None,
        range_start=start,
        range_end=today,
    )
    try:
        raw, source = await sources.fetch_bars(symbol, period, start, today)
        if full and not raw:
            raise SourceError(f"{period} history source returned no rows for initial backfill")
        rows, dropped = clean.clean_bars(symbol, period, raw, source)
        async with conn.transaction():
            written = await market.upsert_bars(conn, rows)
    except Exception as exc:
        await _finish(pool, log_id, "failed", None, Counts(), exc)
        raise
    counts = Counts(fetched=len(raw), written=written, dropped=dropped)
    await _finish(pool, log_id, "success", source, counts, None)
    return counts


async def _sync_factors(
    pool: Pool,
    conn: AsyncConnection[Any],
    symbol: str,
    job_type: JobType,
    today: date,
) -> Counts:
    log_id = await market.insert_sync_log(
        pool,
        job_type=job_type,
        symbol=symbol,
        period=None,
        source=None,
        range_start=BACKFILL_START,
        range_end=today,
    )
    try:
        raw, source = await sources.fetch_factors(symbol, BACKFILL_START, today)
        rows, dropped = clean.clean_factors(symbol, raw)
        written = 0
        if rows:
            async with conn.transaction():
                written = await market.replace_factors(conn, symbol, rows)
    except Exception as exc:
        await _finish(pool, log_id, "failed", None, Counts(), exc)
        raise
    counts = Counts(fetched=len(raw), written=written, dropped=dropped)
    await _finish(pool, log_id, "success", source, counts, None)
    return counts


async def _finish(
    pool: Pool,
    log_id: int,
    status: str,
    source: Source | None,
    counts: Counts,
    error: BaseException | None,
) -> None:
    message = None if error is None else f"{type(error).__name__}: {error}"[:ERROR_LIMIT]
    await market.finish_sync_log(
        pool,
        log_id,
        status=status,
        source=source,
        fetched=counts.fetched,
        written=counts.written,
        dropped=counts.dropped,
        error=message,
    )
