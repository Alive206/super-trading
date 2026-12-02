"""Read-through history contract against Postgres; provider calls are mocked."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from datetime import date
from unittest.mock import patch

import pytest
import pytest_asyncio

from ingest.datasource import history
from ingest.datasource.errors import SourceError
from ingest.datasource.models import RawBar
from ingest.domain import StockRow
from ingest.services import bar_cache
from shared.db import Pool, create_pool

DSN = os.environ.get("ST_TEST_DSN", "")
SYMBOL = "900002.SH"
pytestmark = pytest.mark.skipif(not DSN, reason="ST_TEST_DSN is not set")


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[Pool]:
    value = create_pool(DSN, max_size=4)
    await value.open()
    from ingest.store import market

    await market.upsert_stocks(value, [StockRow(SYMBOL, "缓存测试", "SH", "L", None, None, "HC")])
    try:
        yield value
    finally:
        async with value.connection() as conn:
            for table in (
                "trade_market_bar_cache",
                "trade_market_kline_bar",
                "trade_market_adj_factor",
                "trade_market_stock_basic",
            ):
                await conn.execute(f"DELETE FROM {table} WHERE symbol = %s", (SYMBOL,))
        await value.close()


def raw(day: date) -> RawBar:
    return RawBar(day, 10, 11, 9, 10.5, 1000, 10500)


async def test_first_miss_persists_second_hit_survives_provider_outage_and_has_no_2015_floor(
    pool: Pool,
) -> None:
    def page(symbol: str, period: str, start: date, end: date) -> list[RawBar]:
        return [
            raw(day)
            for day in [date(1993, 12, 8), date(2026, 11, 30), date(2026, 12, 1)]
            if start <= day <= end
        ]

    with (
        patch.object(history, "first_date", return_value=date(1993, 12, 8)) as first,
        patch.object(history, "page", side_effect=page) as upstream,
        patch.object(bar_cache, "today_shanghai", return_value=date(2026, 12, 1)),
    ):
        result = await bar_cache.bars(pool, SYMBOL, "day", "raw", 1, None)
        assert result["bars"][0]["date"] == "2026-12-01"
        assert result["hasMore"]
        calls = upstream.call_count
        result2 = await bar_cache.bars(pool, SYMBOL, "day", "raw", 1, None)
        assert result2 == result
        assert upstream.call_count == calls
        older = await bar_cache.bars(pool, SYMBOL, "day", "raw", 10, date(2000, 1, 1))
        assert older["bars"][0]["date"] == "1993-12-08"
        assert older["hasMore"] is False
        assert older["historyStart"] == "1993-12-08"
        assert older["listingDate"] is None
        first.assert_called_once()
        calls = upstream.call_count
        await bar_cache.bars(pool, SYMBOL, "day", "raw", 10, date(2000, 1, 1))
        assert upstream.call_count == calls

        async with pool.connection() as conn:
            await conn.execute(
                "UPDATE trade_market_stock_basic SET list_date=%s WHERE symbol=%s",
                (date(1993, 12, 8), SYMBOL),
            )
        verified = await bar_cache.bars(pool, SYMBOL, "day", "raw", 10, date(2000, 1, 1))
        assert verified["listingDate"] == "1993-12-08"


async def test_overlapping_requests_fill_missing_page_once(pool: Pool) -> None:
    with (
        patch.object(history, "first_date", return_value=date(2026, 11, 30)),
        patch.object(
            history,
            "page",
            return_value=[raw(date(2026, 11, 30)), raw(date(2026, 12, 1))],
        ) as upstream,
        patch.object(bar_cache, "today_shanghai", return_value=date(2026, 12, 1)),
    ):
        results = await asyncio.gather(
            *(bar_cache.bars(pool, SYMBOL, "day", "raw", 1, None) for _ in range(3))
        )
        assert all(result["bars"] for result in results)
        assert upstream.call_count == 1


async def test_failed_source_never_marks_range_complete(pool: Pool) -> None:
    with (
        patch.object(history, "first_date", return_value=date(2026, 11, 30)),
        patch.object(history, "page", side_effect=SourceError("offline")),
        patch.object(bar_cache, "today_shanghai", return_value=date(2026, 12, 1)),
        pytest.raises(SourceError),
    ):
        await bar_cache.bars(pool, SYMBOL, "day", "raw", 1, None)
    async with pool.connection() as conn:
        result = await conn.execute(
            "SELECT count(*) FROM trade_market_bar_cache WHERE symbol=%s", (SYMBOL,)
        )
        row = await result.fetchone()
        assert row is not None and row[0] == 0
