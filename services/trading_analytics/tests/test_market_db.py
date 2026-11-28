"""DB-backed tests. They run against PostgreSQL (super_trading_test) via ST_TEST_DSN."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import date
from decimal import Decimal

import pytest
import pytest_asyncio

from ingest.domain import BarRow, FactorRow, StockRow
from ingest.store import market
from shared.db import Pool, create_pool

DSN = os.environ.get("ST_TEST_DSN", "")
SYMBOL = "900001.SH"

pytestmark = pytest.mark.skipif(not DSN, reason="ST_TEST_DSN is not set")


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[Pool]:
    p = create_pool(DSN, max_size=4)
    await p.open()
    try:
        await _wipe(p)
        yield p
    finally:
        await _wipe(p)
        await p.close()


async def _wipe(pool: Pool) -> None:
    async with pool.connection() as conn:
        await conn.execute("DELETE FROM trade_market_sync_log WHERE symbol = %s", (SYMBOL,))
        await conn.execute("DELETE FROM trade_market_adj_factor WHERE symbol = %s", (SYMBOL,))
        await conn.execute("DELETE FROM trade_market_kline_bar WHERE symbol = %s", (SYMBOL,))
        await conn.execute("DELETE FROM trade_market_stock_basic WHERE symbol = %s", (SYMBOL,))


def _stock() -> StockRow:
    return StockRow(
        symbol=SYMBOL,
        name="测试股票",
        exchange="SH",
        list_status="L",
        list_date=None,
        delist_date=None,
        pinyin_abbr="CSGP",
    )


def _bar(day: date, close: str) -> BarRow:
    price = Decimal(close)
    return BarRow(
        symbol=SYMBOL,
        period="day",
        trade_date=day,
        open=price,
        high=price,
        low=price,
        close=price,
        volume=100,
        amount=Decimal("1000.00"),
        source="akshare",
    )


async def test_search_ranks_exact_then_prefix_and_escapes(pool: Pool) -> None:
    await market.upsert_stocks(pool, [_stock()])
    hits = await market.search_stocks(pool, "CSGP", 20)
    assert [h.symbol for h in hits] == [SYMBOL]
    assert await market.search_stocks(pool, "%", 20) == []
    assert await market.search_stocks(pool, "_", 20) == []


async def test_search_ignores_delisted(pool: Pool) -> None:
    stock = _stock()
    await market.upsert_stocks(pool, [stock])
    async with pool.connection() as conn:
        await conn.execute(
            "UPDATE trade_market_stock_basic SET list_status = 'D' WHERE symbol = %s", (SYMBOL,)
        )
    assert await market.search_stocks(pool, "测试", 20) == []


async def test_upsert_bars_is_idempotent(pool: Pool) -> None:
    await market.upsert_stocks(pool, [_stock()])
    day = date(2024, 1, 2)
    async with pool.connection() as conn:
        await market.upsert_bars(conn, [_bar(day, "10.0000")])
        await market.upsert_bars(conn, [_bar(day, "12.0000")])
        await conn.commit()
    assert await market.max_bar_date(pool, SYMBOL, "day") == day
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT count(*), max(close) FROM trade_market_kline_bar WHERE symbol = %s", (SYMBOL,)
        )
        row = await cur.fetchone()
    assert row == (1, Decimal("12.0000"))


async def test_bars_for_pairs_backward_factor_and_orders_ascending(pool: Pool) -> None:
    await market.upsert_stocks(pool, [_stock()])
    async with pool.connection() as conn:
        await market.upsert_bars(
            conn,
            [_bar(date(2024, 1, 2), "10.0000"), _bar(date(2024, 1, 3), "11.0000")],
        )
        await market.replace_factors(
            conn,
            SYMBOL,
            [
                FactorRow(SYMBOL, date(2024, 1, 2), Decimal("1.0")),
                FactorRow(SYMBOL, date(2024, 1, 5), Decimal("2.0")),
            ],
        )
        await conn.commit()
    latest, rows = await market.bars_for(pool, SYMBOL, "day", 10)
    assert latest == Decimal("2.00000000")
    assert [r.trade_date for r in rows] == [date(2024, 1, 2), date(2024, 1, 3)]
    assert [r.factor for r in rows] == [Decimal("1.00000000"), Decimal("1.00000000")]


async def test_replace_factors_clears_previous_series(pool: Pool) -> None:
    await market.upsert_stocks(pool, [_stock()])
    async with pool.connection() as conn:
        await market.replace_factors(
            conn, SYMBOL, [FactorRow(SYMBOL, date(2024, 1, 2), Decimal("1.0"))]
        )
        await market.replace_factors(
            conn, SYMBOL, [FactorRow(SYMBOL, date(2024, 1, 9), Decimal("3.0"))]
        )
        await conn.commit()
    assert await market.max_factor_date(pool, SYMBOL) == date(2024, 1, 9)
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT count(*) FROM trade_market_adj_factor WHERE symbol = %s",
            (SYMBOL,),
        )
        row = await cur.fetchone()
    assert row == (1,)


async def test_symbol_lock_is_exclusive_across_connections(pool: Pool) -> None:
    async with pool.connection() as first, pool.connection() as second:
        assert await market.try_symbol_lock(first, SYMBOL)
        await first.commit()
        assert not await market.try_symbol_lock(second, SYMBOL)
        await second.commit()
        await market.release_symbol_lock(first, SYMBOL)
        await first.commit()
        assert await market.try_symbol_lock(second, SYMBOL)
        await market.release_symbol_lock(second, SYMBOL)
        await second.commit()


async def test_backfill_done_only_after_success(pool: Pool) -> None:
    await market.upsert_stocks(pool, [_stock()])
    assert not await market.backfill_done(pool, SYMBOL, "day")
    log_id = await market.insert_sync_log(
        pool,
        job_type="backfill",
        symbol=SYMBOL,
        period="day",
        source=None,
        range_start=date(2015, 1, 1),
        range_end=date(2024, 1, 2),
    )
    await market.finish_sync_log(
        pool,
        log_id,
        status="failed",
        source=None,
        fetched=0,
        written=0,
        dropped=0,
        error="boom",
    )
    assert not await market.backfill_done(pool, SYMBOL, "day")
    log_id = await market.insert_sync_log(
        pool,
        job_type="backfill",
        symbol=SYMBOL,
        period="day",
        source=None,
        range_start=date(2015, 1, 1),
        range_end=date(2024, 1, 2),
    )
    await market.finish_sync_log(
        pool,
        log_id,
        status="success",
        source="akshare",
        fetched=1,
        written=1,
        dropped=0,
        error=None,
    )
    assert await market.backfill_done(pool, SYMBOL, "day")
