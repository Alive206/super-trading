"""Persistent, non-expiring history cache with date cursors and per-symbol locking."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from psycopg import AsyncConnection

from ingest.datasource import history
from ingest.datasource.errors import SourceError
from ingest.datasource.fetch import call_with_retry
from ingest.domain import Adjust, BarView, Period
from ingest.services import adjustment, clean
from ingest.store import market
from ingest.timeutil import today_shanghai
from shared.db import Pool
from shared.timeouts import MARKET_SOURCE_SECONDS

log = logging.getLogger(__name__)


async def bars(
    pool: Pool,
    symbol: str,
    period: Period,
    adjust: Adjust,
    limit: int,
    before: date | None,
) -> dict[str, Any]:
    # Advisory transaction lock avoids duplicate writes across overlapping browser requests.
    # History remains available indefinitely; only newly missing date ranges are fetched.
    async with pool.connection() as conn, conn.transaction():
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (f"bar_cache:{symbol}:{period}",),
        )
        latest, rows = await _read(conn, symbol, period, limit + 1, before)
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT range_start, range_end, history_start "
                "FROM trade_market_bar_cache WHERE symbol = %s AND period = %s "
                "ORDER BY range_start",
                (symbol, period),
            )
            ranges = await cur.fetchall()
        history_start = min((r[2] for r in ranges), default=None)
        end = min(today_shanghai(), before - timedelta(days=1)) if before else today_shanghai()
        tail_missing = (
            before is None
            and rows
            and rows[-1].trade_date < end
            and not any(a <= rows[-1].trade_date and b >= end for a, b, _ in ranges)
        )
        needs_page = len(rows) <= limit
        error = None
        try:
            if needs_page or tail_missing:
                if history_start is None:
                    history_start = await call_with_retry(
                        history.first_date, symbol, timeout=MARKET_SOURCE_SECONDS,
                        retries=1, label="history start"
                    )
                assert history_start is not None
                cursor = end
                while cursor >= history_start:
                    if len(rows) > limit and not tail_missing:
                        break
                    # Daily pages stay below 640 rows. Wider calendar spans for weekly/monthly
                    # series still stay bounded while avoiding one request per two years.
                    span = {"day": 599, "week": 3000, "month": 15000}[period]
                    start = max(history_start, cursor - timedelta(days=span))
                    covering = next(((a, b) for a, b, _ in ranges if a <= cursor <= b), None)
                    if covering:
                        cursor = covering[0] - timedelta(days=1)
                        continue
                    # Never refetch an already-covered historical interval.
                    boundaries = [b for _, b, _ in ranges if start <= b < cursor]
                    if boundaries:
                        start = max(boundaries) + timedelta(days=1)
                    raw = await call_with_retry(
                        history.page,
                        symbol,
                        period,
                        start,
                        cursor,
                        timeout=MARKET_SOURCE_SECONDS,
                        retries=1,
                        label="history page",
                    )
                    cleaned, dropped = clean.clean_bars(symbol, period, raw, "tencent")
                    if dropped:
                        raise SourceError("invalid history rows; range not cached")
                    await market.upsert_bars(conn, cleaned)
                    await market.record_cache_range(
                        conn, symbol, period, start, cursor, history_start
                    )
                    # Reads on the same connection see this transaction's new rows.
                    ranges.append((start, cursor, history_start))
                    latest, rows = await _read(conn, symbol, period, limit + 1, before)
                    tail_missing = False
                    cursor = start - timedelta(days=1)
                    if before is None and len(rows) > limit:
                        break
        except (SourceError, TimeoutError) as exc:
            error = str(exc)
            log.warning("history fill failed for %s: %s", symbol, type(exc).__name__)
        if not rows and error:
            raise SourceError("history unavailable")
        # Extra row signals an immediate cache hit; otherwise use the real provider start.
        has_more = len(rows) > limit or bool(
            rows and (history_start is None or rows[0].trade_date > history_start)
        )
        values, adjusted = adjustment.adjust_bars(rows[-limit:], latest, adjust)
        async with conn.cursor() as cur:
            await cur.execute("SELECT list_date FROM trade_market_stock_basic WHERE symbol = %s",
                              (symbol,))
            stock = await cur.fetchone()
        listed = stock[0] if stock else None
        return {
            "bars": values,
            "adjusted": adjusted,
            "hasMore": has_more,
            "nextBefore": values[0]["date"] if values else None,
            "cacheWarning": "部分历史数据暂不可用，可重试" if error else None,
            "historyStart": history_start.isoformat() if history_start else None,
            "listingDate": listed.isoformat() if listed else None,
        }


async def _read(
    conn: AsyncConnection[Any],
    symbol: str,
    period: Period,
    limit: int,
    before: date | None,
) -> tuple[Decimal | None, list[BarView]]:
    from psycopg.rows import class_row

    from ingest.domain import BarView

    async with conn.cursor(row_factory=class_row(BarView)) as cur:
        await cur.execute(
            market.BARS_SQL, {"symbol": symbol, "period": period, "limit": limit, "before": before}
        )
        rows = await cur.fetchall()
    async with conn.cursor() as cur:
        await cur.execute(market.LATEST_FACTOR_SQL, (symbol,))
        latest = await cur.fetchone()
    return latest[0] if latest else None, list(reversed(rows))
