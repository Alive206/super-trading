from __future__ import annotations

import asyncio
import time
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from agent.clients.base import ServiceClient
from ingest.datasource.errors import SourceError
from ingest.datasource.fetch import call_with_retry
from ingest.services import insights, live
from shared.timeouts import MARKET_QUERY_SECONDS, MARKET_SOURCE_SECONDS
from tests.react_fakes import ScriptedModel, call
from tests.test_clients import FixedSource
from tests.test_graph_behaviour import FakeIngest
from tests.test_react import run_model


async def test_market_http_uses_minute_timeout_and_shared_retry_deadline() -> None:
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.extensions["timeout"]["read"] == 60
        if calls == 1:
            return httpx.Response(500)
        await asyncio.sleep(1)
        return httpx.Response(200, json={"code": 0, "data": {}})

    client = ServiceClient(
        "ingest",
        FixedSource(["127.0.0.1:8101"]),
        timeout=MARKET_QUERY_SECONDS,
        total_timeout=0.02,
        backoff=0,
        transport=httpx.MockTransport(handler),
    )
    try:
        async with asyncio.timeout(0.2):
            with pytest.raises(TimeoutError):
                await client.get("/internal/market/stocks/sectors")
        assert calls == 2
    finally:
        await client.aclose()


async def test_data_tool_gets_sixty_seconds_but_reserves_run_closing_time() -> None:
    original = asyncio.wait_for
    observed: list[float] = []

    async def record(awaitable: Any, timeout: float | None) -> Any:
        if getattr(awaitable, "__name__", "") == "dispatch":
            assert timeout is not None
            observed.append(timeout)
        return await original(awaitable, timeout)

    ingest = FakeIngest()
    ingest.overview = AsyncMock(return_value={"items": []})  # type: ignore[attr-defined]
    for budget in (180, 45):
        with patch("agent.tools.executor.asyncio.wait_for", side_effect=record):
            await run_model(
                ScriptedModel([call("get_sector_overview"), "数据缺失。"]),
                ingest,
                deadline=time.monotonic() + budget,
            )
    assert observed[0] == 60
    assert 0 < observed[1] <= 15


async def test_source_timeout_budget_includes_retries_without_extra_minute() -> None:
    def slow() -> int:
        time.sleep(0.04)
        return 1

    async with asyncio.timeout(0.2):
        with pytest.raises(SourceError):
            await call_with_retry(slow, timeout=0.01, retries=2)


async def test_quote_sector_and_flow_sources_use_extended_budget() -> None:
    live._cache.clear()
    live._cooldowns.clear()
    try:
        with patch.object(
            live, "call_with_retry", new=AsyncMock(return_value={"price": 1})
        ) as fetch:
            await live.quote("600519.SH")
        assert fetch.await_args is not None
        assert fetch.await_args.kwargs["timeout"] == MARKET_SOURCE_SECONDS
        with patch.object(live, "call_with_retry", new=AsyncMock(return_value=[])) as fetch:
            await insights.sectors()
        assert fetch.await_args is not None
        assert fetch.await_args.kwargs.get("timeout", MARKET_SOURCE_SECONDS) == 58
        with patch.object(insights, "call_with_retry", new=AsyncMock(return_value=[])) as fetch:
            await insights.flows("600519.SH")
        assert fetch.await_args is not None
        assert fetch.await_args.kwargs["timeout"] == 58
        assert insights.FLOW_TOTAL_SECONDS == insights.SECTOR_BUDGET_SECONDS == 58
    finally:
        live._cache.clear()
        live._cooldowns.clear()
