"""Market-wide backfill prioritizes verified daily history and ignores empty full syncs."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from ingest.datasource.errors import SourceError
from ingest.domain import Counts
from ingest.scheduler import jobs
from ingest.services import sources, sync
from ingest.store import market


async def test_market_backfill_fetches_daily_bars_without_rate_limited_series() -> None:
    pool = AsyncMock()
    symbols = [SimpleNamespace(symbol="600519.SH"), SimpleNamespace(symbol="000001.SZ")]
    fetch = AsyncMock(return_value=Counts(fetched=1, written=1))
    with (
        patch.object(jobs, "_refresh_stock_list", new=AsyncMock()),
        patch("ingest.scheduler.jobs.market.list_stocks", new=AsyncMock(return_value=symbols)),
        patch.object(sync, "sync_symbol", new=fetch),
    ):
        result = await jobs.run_backfill(pool, concurrency=2)

    assert result == {"ok": 2, "busy": 0, "failed": 0}
    assert fetch.await_count == 2
    assert all(call.kwargs["periods"] == ("day",) for call in fetch.await_args_list)
    assert all(call.kwargs["include_factors"] is False for call in fetch.await_args_list)


async def test_initial_backfill_does_not_mark_an_empty_source_as_success() -> None:
    pool = AsyncMock()
    conn = AsyncMock()
    with (
        patch.object(market, "backfill_done", new=AsyncMock(return_value=False)),
        patch.object(market, "max_bar_date", new=AsyncMock(return_value=None)),
        patch.object(market, "insert_sync_log", new=AsyncMock(return_value=1)),
        patch.object(sources, "fetch_bars", new=AsyncMock(return_value=([], "tushare"))),
        patch.object(sync, "_finish", new=AsyncMock()) as finish,
        pytest.raises(SourceError, match="returned no rows"),
    ):
        await sync._sync_bars(pool, conn, "600519.SH", "day", "backfill", date(2026, 12, 14))

    finish.assert_awaited_once()
    assert finish.await_args is not None
    assert finish.await_args.args[2] == "failed"
    assert finish.await_args.args[3] is None
