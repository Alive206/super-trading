from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import class_row

from ingest.domain import BarRow, BarView, FactorRow, Period, SearchHit, StockRow
from ingest.services.text import escape_like
from shared.db import Pool

SEARCH_RANK_SQL = """
SELECT symbol, name, exchange, pinyin_abbr
FROM trade_market_stock_basic
WHERE list_status = 'L'
  AND (name ILIKE %(pattern)s ESCAPE '\\'
       OR symbol ILIKE %(pattern)s ESCAPE '\\'
       OR pinyin_abbr ILIKE %(pattern)s ESCAPE '\\')
ORDER BY
  CASE
    WHEN name = %(exact)s OR symbol = %(exact)s OR pinyin_abbr = %(exact_upper)s THEN 0
    WHEN name ILIKE %(prefix)s ESCAPE '\\' OR symbol ILIKE %(prefix)s ESCAPE '\\'
         OR pinyin_abbr ILIKE %(prefix)s ESCAPE '\\' THEN 1
    ELSE 2
  END,
  symbol
LIMIT %(limit)s
"""

BARS_SQL = """
SELECT k.trade_date, k.open, k.high, k.low, k.close, k.volume, k.amount, a.factor
FROM trade_market_kline_bar k
LEFT JOIN LATERAL (
  SELECT f.factor
  FROM trade_market_adj_factor f
  WHERE f.symbol = k.symbol AND f.trade_date <= k.trade_date
  ORDER BY f.trade_date DESC
  LIMIT 1
) a ON true
WHERE k.symbol = %(symbol)s AND k.period = %(period)s
  AND (%(before)s::date IS NULL OR k.trade_date < %(before)s::date)
ORDER BY k.trade_date DESC
LIMIT %(limit)s
"""

LATEST_FACTOR_SQL = """
SELECT factor FROM trade_market_adj_factor
WHERE symbol = %s
ORDER BY trade_date DESC
LIMIT 1
"""


async def upsert_stocks(pool: Pool, rows: Sequence[StockRow]) -> int:
    if not rows:
        return 0
    params = [
        (
            r.symbol,
            r.name,
            r.exchange,
            r.list_status,
            r.list_date,
            r.delist_date,
            r.pinyin_abbr,
        )
        for r in rows
    ]
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.executemany(
            """
            INSERT INTO trade_market_stock_basic
              (symbol, name, exchange, list_status, list_date, delist_date, pinyin_abbr, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, now())
            ON CONFLICT (symbol) DO UPDATE SET
              name = EXCLUDED.name,
              exchange = EXCLUDED.exchange,
              list_status = EXCLUDED.list_status,
              list_date = COALESCE(EXCLUDED.list_date, trade_market_stock_basic.list_date),
              delist_date = COALESCE(EXCLUDED.delist_date, trade_market_stock_basic.delist_date),
              pinyin_abbr = EXCLUDED.pinyin_abbr,
              updated_at = now()
            """,
            params,
        )
    return len(rows)


async def upsert_calendar(pool: Pool, rows: Sequence[tuple[date, bool]]) -> int:
    if not rows:
        return 0
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.executemany(
            """
            INSERT INTO trade_market_trade_cal (cal_date, is_open) VALUES (%s, %s)
            ON CONFLICT (cal_date) DO UPDATE SET is_open = EXCLUDED.is_open
            """,
            rows,
        )
    return len(rows)


async def upsert_bars(conn: AsyncConnection[Any], rows: Sequence[BarRow]) -> int:
    if not rows:
        return 0
    params = [
        (
            r.symbol,
            r.period,
            r.trade_date,
            r.open,
            r.high,
            r.low,
            r.close,
            r.volume,
            r.amount,
            r.source,
        )
        for r in rows
    ]
    async with conn.cursor() as cur:
        await cur.executemany(
            """
            INSERT INTO trade_market_kline_bar
              (symbol, period, trade_date, open, high, low, close, volume, amount, source,
               updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
            ON CONFLICT (symbol, period, trade_date) DO UPDATE SET
              open = EXCLUDED.open,
              high = EXCLUDED.high,
              low = EXCLUDED.low,
              close = EXCLUDED.close,
              volume = EXCLUDED.volume,
              amount = EXCLUDED.amount,
              source = EXCLUDED.source,
              updated_at = now()
            """,
            params,
        )
    return len(rows)


async def upsert_factors(conn: AsyncConnection[Any], rows: Sequence[FactorRow]) -> int:
    if not rows:
        return 0
    async with conn.cursor() as cur:
        await cur.executemany(
            """
            INSERT INTO trade_market_adj_factor (symbol, trade_date, factor) VALUES (%s, %s, %s)
            ON CONFLICT (symbol, trade_date) DO UPDATE SET factor = EXCLUDED.factor
            """,
            [(r.symbol, r.trade_date, r.factor) for r in rows],
        )
    return len(rows)


async def replace_factors(
    conn: AsyncConnection[Any], symbol: str, rows: Sequence[FactorRow]
) -> int:
    """Swap the whole series so one symbol never mixes factors from two sources."""
    async with conn.cursor() as cur:
        await cur.execute("DELETE FROM trade_market_adj_factor WHERE symbol = %s", (symbol,))
    return await upsert_factors(conn, rows)


async def max_bar_date(pool: Pool, symbol: str, period: Period) -> date | None:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT max(trade_date) FROM trade_market_kline_bar WHERE symbol = %s AND period = %s",
            (symbol, period),
        )
        row = await cur.fetchone()
    value: date | None = row[0] if row else None
    return value


async def max_factor_date(pool: Pool, symbol: str) -> date | None:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT max(trade_date) FROM trade_market_adj_factor "
            "WHERE symbol = %s",
            (symbol,),
        )
        row = await cur.fetchone()
    value: date | None = row[0] if row else None
    return value


async def symbol_exists(pool: Pool, symbol: str) -> bool:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute("SELECT 1 FROM trade_market_stock_basic WHERE symbol = %s", (symbol,))
        return await cur.fetchone() is not None


async def search_stocks(pool: Pool, q: str, limit: int) -> list[SearchHit]:
    escaped = escape_like(q)
    params = {
        "pattern": f"%{escaped}%",
        "prefix": f"{escaped}%",
        "exact": q,
        "exact_upper": q.upper(),
        "limit": limit,
    }
    async with pool.connection() as conn, conn.cursor(row_factory=class_row(SearchHit)) as cur:
        await cur.execute(SEARCH_RANK_SQL, params)
        return await cur.fetchall()


async def bars_for(
    pool: Pool, symbol: str, period: Period, limit: int, before: date | None = None
) -> tuple[Decimal | None, list[BarView]]:
    async with pool.connection() as conn:
        async with conn.cursor(row_factory=class_row(BarView)) as cur:
            await cur.execute(BARS_SQL, {"symbol": symbol, "period": period,
                                       "limit": limit, "before": before})
            rows = await cur.fetchall()
        async with conn.cursor() as cur:
            await cur.execute(LATEST_FACTOR_SQL, (symbol,))
            latest_row = await cur.fetchone()
    latest = latest_row[0] if latest_row else None
    rows.reverse()
    return latest, rows


async def cache_ranges(pool: Pool, symbol: str, period: Period) -> list[tuple[date, date, date]]:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT range_start, range_end, history_start FROM trade_market_bar_cache "
            "WHERE symbol = %s AND period = %s ORDER BY range_start", (symbol, period)
        )
        return await cur.fetchall()


async def record_cache_range(
    conn: AsyncConnection[Any], symbol: str, period: Period, start: date, end: date,
    history_start: date,
) -> None:
    await conn.execute(
        "INSERT INTO trade_market_bar_cache "
        "(symbol, period, range_start, range_end, history_start) "
        "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (symbol, period, range_start, range_end) "
        "DO UPDATE SET history_start = EXCLUDED.history_start, fetched_at = now()",
        (symbol, period, start, end, history_start),
    )


async def insert_sync_log(
    pool: Pool,
    *,
    job_type: str,
    symbol: str | None,
    period: str | None,
    source: str | None,
    range_start: date | None,
    range_end: date | None,
) -> int:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            """
            INSERT INTO trade_market_sync_log
              (job_type, symbol, period, source, range_start, range_end, status)
            VALUES (%s, %s, %s, %s, %s, %s, 'running')
            RETURNING id
            """,
            (job_type, symbol, period, source, range_start, range_end),
        )
        row = await cur.fetchone()
    assert row is not None
    return int(row[0])


async def finish_sync_log(
    pool: Pool,
    log_id: int,
    *,
    status: str,
    source: str | None,
    fetched: int,
    written: int,
    dropped: int,
    error: str | None,
) -> None:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE trade_market_sync_log
            SET status = %s, source = %s, fetched_rows = %s, written_rows = %s,
                dropped_rows = %s, error = %s, finished_at = now()
            WHERE id = %s
            """,
            (status, source, fetched, written, dropped, error, log_id),
        )


async def backfill_done(pool: Pool, symbol: str, period: Period) -> bool:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            """
            SELECT 1 FROM trade_market_sync_log
            WHERE job_type = 'backfill' AND symbol = %s AND period = %s AND status = 'success'
            LIMIT 1
            """,
            (symbol, period),
        )
        return await cur.fetchone() is not None


async def try_symbol_lock(conn: AsyncConnection[Any], symbol: str) -> bool:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))",
            (f"kline_sync:{symbol}",),
        )
        row = await cur.fetchone()
    return bool(row and row[0])


async def release_symbol_lock(conn: AsyncConnection[Any], symbol: str) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT pg_advisory_unlock(hashtextextended(%s, 0))",
            (f"kline_sync:{symbol}",),
        )


async def list_stocks(pool: Pool) -> list[StockRow]:
    async with pool.connection() as conn, conn.cursor(row_factory=class_row(StockRow)) as cur:
        await cur.execute(
            "SELECT symbol, name, exchange, list_status, list_date, delist_date, pinyin_abbr "
            "FROM trade_market_stock_basic WHERE list_status = 'L' ORDER BY symbol"
        )
        return await cur.fetchall()


async def trade_days_between(pool: Pool, start: date, end: date) -> list[date]:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT cal_date FROM trade_market_trade_cal "
            "WHERE is_open AND cal_date BETWEEN %s AND %s ORDER BY cal_date",
            (start, end),
        )
        rows = await cur.fetchall()
    return [r[0] for r in rows]


async def last_trade_day_on_or_before(pool: Pool, day: date) -> date | None:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT max(cal_date) FROM trade_market_trade_cal WHERE is_open AND cal_date <= %s",
            (day,),
        )
        row = await cur.fetchone()
    value: date | None = row[0] if row else None
    return value


async def is_open_day(pool: Pool, day: date) -> bool | None:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute("SELECT is_open FROM trade_market_trade_cal WHERE cal_date = %s", (day,))
        row = await cur.fetchone()
    return None if row is None else bool(row[0])
