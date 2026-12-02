from datetime import datetime
from typing import Any, cast
from unittest.mock import AsyncMock

import httpx
import pytest
from psycopg_pool import AsyncConnectionPool

from ingest.services import live, realtime
from ingest.timeutil import TZ
from shared.discovery import EtcdDiscovery


@pytest.mark.parametrize("opened", [False, None, True])
async def test_fanout_deduplicates_and_cold_fetch_does_not_repeat(
    monkeypatch: pytest.MonkeyPatch, opened: bool | None
) -> None:
    discovery = EtcdDiscovery(["localhost:2379"], "account_center")
    monkeypatch.setattr(discovery, "addresses", lambda: ["first:8881", "second:8881"])
    calendar = AsyncMock(return_value=opened)
    monkeypatch.setattr(realtime, "is_open_day", calendar)
    fetch_quote = AsyncMock(return_value={"symbol": "600519.SH", "price": 123})
    fetch_intraday = AsyncMock(return_value={"symbol": "600519.SH", "points": []})
    monkeypatch.setattr(live, "quote", fetch_quote)
    monkeypatch.setattr(live, "intraday", fetch_intraday)
    pushes: list[str] = []

    def transport(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Internal-Secret"] == "test-secret"
        if request.method == "GET":
            return httpx.Response(200, json={"code": 0, "data": {"symbols": ["600519.SH"]}})
        pushes.append(request.url.host or "")
        return httpx.Response(200, json={"code": 0, "data": {"accepted": 1}})

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(transport), headers={"X-Internal-Secret": "test-secret"}
    ) as client:
        publisher = realtime.RealtimePublisher(
            cast(AsyncConnectionPool[Any], None), discovery, client
        )
        now = datetime(2026, 12, 2, 10, 0, tzinfo=TZ)
        await publisher.tick(now)
        await publisher.tick(now)
        assert fetch_quote.await_count == (2 if opened else 1)
        assert fetch_intraday.await_count == fetch_quote.await_count
        assert sorted(pushes) == ["first", "first", "second", "second"]


async def test_partial_source_failure_is_not_replaced_with_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(live, "quote", AsyncMock(side_effect=TimeoutError))
    monkeypatch.setattr(live, "intraday", AsyncMock(return_value={"points": []}))
    discovery = EtcdDiscovery(["localhost:2379"], "account_center")
    async with httpx.AsyncClient() as client:
        publisher = realtime.RealtimePublisher(
            cast(AsyncConnectionPool[Any], None), discovery, client
        )
        result = await publisher.snapshot("600519.SH")
        assert result is not None and "quote" not in result and "intraday" in result
