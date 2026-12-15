"""Whole-market strategy defaults, ranking, coverage and real PostgreSQL query bounds."""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from langchain_core.messages import AIMessage
from langgraph.runtime import Runtime

from agent.graph.runtime import RunContext
from agent.services.runner import RunDeps
from agent.strategies.compiler import build_compiler
from agent.strategies.defaults import trend_preset
from agent.strategies.execution import ExecutionContext, assess
from ingest.main import create_app
from ingest.services import screening
from ingest.store import market as market_store
from ingest.store import screening as screening_store
from shared.db import create_pool
from shared.strategy_rules import Definition

PROMPT = (
    "通过指标检查市场，判断具备上升趋势的股票。并从中挑选五只上升趋势最强的股票。"
    "标的范围是整个市场，观察区间是日K近一个月"
)
DAY = date(2026, 12, 7)
DAYS = [DAY - timedelta(days=i) for i in range(20, -1, -1)]


def preset() -> Definition:
    result = trend_preset(PROMPT)
    assert result is not None
    return result


def rows(symbol: str, growth: int = 1) -> list[dict[str, Any]]:
    return [
        {
            "symbol": symbol,
            "trade_date": day,
            "open": Decimal(100 + i * growth),
            "high": Decimal(101 + i * growth),
            "low": Decimal(99 + i * growth),
            "close": Decimal(100 + i * growth),
            "volume": 1000,
            "amount": Decimal(100000),
            "factor": None,
        }
        for i, day in enumerate(DAYS)
    ]


async def test_monthly_market_prompt_compiles_without_codes_or_model_clarification() -> None:
    model = AsyncMock()
    model.ainvoke.side_effect = [
        AIMessage(content='{"queries":[]}'),
        AIMessage(content=json.dumps({"definition": preset().model_dump(), "questions": []})),
    ]
    ingest = AsyncMock()
    ingest.overview.return_value = {"items": [{"name": "沪深300"}]}
    ingest.screen.return_value = {"summary": "数据不足", "coverage": {"eligible": 0, "total": 1}}
    result = await build_compiler().ainvoke(
        {"prompt": PROMPT}, context=RunContext(model, ingest, "monthly-default")
    )
    assert result["result"]["status"] == "ready"
    definition = Definition.model_validate(result["result"]["definition"])
    assert definition.universe.type == "market"
    assert (
        definition.selection and definition.selection.window == 20 and definition.selection.top == 5
    )
    assert definition.adjust == "raw"
    assert any("20个交易日" in assumption for assumption in definition.assumptions)
    assert model.ainvoke.await_count == 2
    ingest.overview.assert_awaited_once()
    ingest.screen.assert_awaited_once()


async def test_market_screen_route_keeps_internal_secret_boundary() -> None:
    import httpx

    from shared.settings import settings

    app = create_app()
    result = {"symbols": [], "items": [], "coverage": {"total": 2}, "dataDate": str(DAY)}
    with patch("ingest.routers.screening.screen", new=AsyncMock(return_value=result)):
        app.state.pool = AsyncMock()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            body = {"definition": preset().model_dump(), "date": str(DAY)}
            assert (await client.post("/internal/market/screen", json=body)).status_code == 401
            response = await client.post(
                "/internal/market/screen",
                json=body,
                headers={"X-Internal-Secret": settings.internal_secret},
            )
            assert response.status_code == 200
            assert response.json()["data"]["coverage"]["total"] == 2


@pytest.mark.parametrize(
    "extra",
    [
        "且RSI14大于60",
        "排除ST",
        "只看市值100亿以上",
        "改成近60日",
        "必须前复权",
        "只选择盈利企业",
        "且连续红三兵",
    ],
)
def test_preset_does_not_silently_drop_explicit_custom_requirements(extra: str) -> None:
    assert trend_preset(PROMPT + extra) is None


async def test_market_scan_ranks_actual_returns_and_reports_missing_coverage() -> None:
    universe = [{"symbol": f"60000{i}.SH", "name": f"测试{i}"} for i in range(8)]
    data = [row for i in range(6) for row in rows(universe[i]["symbol"], i + 1)]
    data.extend(rows(universe[6]["symbol"])[:-1])  # stale latest date
    data.extend(rows(universe[7]["symbol"])[1:])  # insufficient lookback
    with (
        patch.object(screening_store, "universe", new=AsyncMock(return_value=universe)),
        patch.object(screening_store, "batch", new=AsyncMock(return_value=data)),
        patch.object(market_store, "last_trade_day_on_or_before", new=AsyncMock(return_value=DAY)),
        patch.object(market_store, "trade_days_between", new=AsyncMock(return_value=DAYS)),
    ):
        result = await screening.screen(AsyncMock(), preset(), DAY)
    assert [item["symbol"] for item in result["items"]] == [f"60000{i}.SH" for i in (5, 4, 3, 2, 1)]
    assert result["items"][0]["score"] == "120.0"
    assert result["coverage"]["eligible"] == 6
    assert result["coverage"]["missing"] == result["coverage"]["insufficient"] == 1
    assert result["rankingScope"] == "covered"
    assert "全市场筛选完成" not in result["summary"]


def test_adjustment_is_required_when_requested_and_zero_volume_is_excluded() -> None:
    definition = preset()
    definition.adjust = "qfq"
    assert screening.assess_candidate(definition, rows("600519.SH"), DAY, DAYS)[1] == "unadjusted"
    data = rows("600519.SH")
    for row in data:
        row["factor"] = Decimal(1)
    result, reason = screening.assess_candidate(definition, data, DAY, DAYS)
    assert result and reason == "eligible"
    data[-1]["volume"] = 0
    assert screening.assess_candidate(definition, data, DAY, DAYS)[1] == "insufficient"


async def test_market_execution_uses_batch_endpoint_and_skips_per_stock_calls() -> None:
    ingest = AsyncMock()
    ingest.calendar.return_value = {"state": "open", "latestTradingDate": str(DAY)}
    ingest.screen.return_value = {
        "outcome": "triggered",
        "symbols": ["600519.SH"],
        "items": [{"symbol": "600519.SH", "value": True}],
        "coverage": {"total": 5581},
        "summary": "已覆盖标的筛选完成",
    }
    ingest.ensure_backfill.return_value = {"started": True, "running": True}
    execution: dict[str, Any] = {
        "id": 1,
        "user_id": 1,
        "scheduled_for": 1796620800000,
        "settings": {"trading_days_only": True},
        "result": None,
    }
    with patch("agent.strategies.execution.store.one", new=AsyncMock()):
        result = await assess(
            {},
            Runtime(
                context=ExecutionContext(
                    RunDeps(AsyncMock(), AsyncMock(), ingest, None), execution, preset()
                )
            ),
        )
    assert result["assessment"]["coverage"]["total"] == 5581
    ingest.screen.assert_awaited_once()
    ingest.bars.assert_not_awaited()


async def test_partial_market_coverage_defers_when_backfill_start_fails() -> None:
    ingest = AsyncMock()
    ingest.calendar.return_value = {"state": "open", "latestTradingDate": str(DAY)}
    ingest.running_jobs.return_value = []
    ingest.screen.return_value = {
        "outcome": "triggered",
        "symbols": ["600519.SH"],
        "items": [{"symbol": "600519.SH", "value": True}],
        "coverage": {"total": 5581, "eligible": 7, "missing": 5574},
        "dataDate": str(DAY),
        "rankingScope": "covered",
    }
    ingest.ensure_backfill.side_effect = ConnectionError("ingest temporarily unavailable")
    execution: dict[str, Any] = {
        "id": 17,
        "user_id": 1,
        "slot": "manual:test",
        "scheduled_for": int(datetime(2026, 12, 7, tzinfo=UTC).timestamp() * 1000),
        "settings": {"trading_days_only": True},
        "result": None,
    }
    writes: list[dict[str, Any]] = []

    async def save_result(_pool: Any, _sql: str, params: tuple[Any, ...]) -> dict[str, int]:
        writes.append(params[0].obj)
        return {"id": execution["id"]}

    deps = RunDeps(AsyncMock(), AsyncMock(), ingest, None)
    with patch("agent.strategies.execution.store.one", new=save_result):
        result = await assess({}, Runtime(context=ExecutionContext(deps, execution, preset())))

    assessment = result["assessment"]
    assert assessment["defer"] is True
    assert assessment["retryAfter"] > int(datetime.now(UTC).timestamp() * 1000)
    assert assessment["coverage"] == {"total": 5581, "eligible": 7, "missing": 5574}
    assert assessment["items"][0]["symbol"] == "600519.SH"
    assert "稍后重试" in assessment["summary"]
    assert len(writes) == 2
    assert writes[0]["coverage"] == assessment["coverage"]
    assert writes[1]["defer"] is True


async def test_running_backfill_refreshes_screen_coverage_instead_of_freezing_old_result() -> None:
    ingest = AsyncMock()
    ingest.calendar.return_value = {"state": "open", "latestTradingDate": str(DAY)}
    ingest.running_jobs.return_value = ["backfill"]
    ingest.screen.return_value = {
        "outcome": "triggered",
        "symbols": ["600519.SH"],
        "items": [{"symbol": "600519.SH", "value": True}],
        "coverage": {"total": 5585, "eligible": 5548, "missing": 6, "insufficient": 31},
        "dataDate": str(DAY),
        "rankingScope": "covered",
    }
    ingest.ensure_backfill.return_value = {"started": False, "running": True}
    execution: dict[str, Any] = {
        "id": 18,
        "user_id": 1,
        "slot": "manual:refresh",
        "scheduled_for": int(datetime(2026, 12, 7, tzinfo=UTC).timestamp() * 1000),
        "settings": {"trading_days_only": True},
        "result": {
            "coverage": {"total": 5585, "eligible": 7, "missing": 5578},
            "warmupAttempts": 98,
            "rankingScope": "covered",
        },
    }

    async def save_result(_pool: Any, _sql: str, params: tuple[Any, ...]) -> dict[str, int]:
        return {"id": execution["id"]}

    deps = RunDeps(AsyncMock(), AsyncMock(), ingest, None)
    with patch("agent.strategies.execution.store.one", new=save_result):
        result = await assess({}, Runtime(context=ExecutionContext(deps, execution, preset())))

    assessment = result["assessment"]
    assert assessment["coverage"]["eligible"] == 5548
    assert assessment["warmupAttempts"] == 99
    assert assessment["defer"] is True
    assert assessment["items"][0]["symbol"] == "600519.SH"
    ingest.screen.assert_awaited_once()
    ingest.ensure_backfill.assert_awaited_once()


def test_market_warmup_deadline_keeps_verified_candidates_for_limited_result() -> None:
    from agent.strategies.execution import _defer_market_warmup

    result = _defer_market_warmup(
        {"symbols": ["600519.SH"], "items": [{"symbol": "600519.SH"}], "warmupAttempts": 180},
        "全市场行情正在首次入库",
    )
    assert result["defer"] is False
    assert result["symbols"] == ["600519.SH"]
    assert result["warmupStatus"] == "incomplete"


@pytest.mark.skipif(not os.environ.get("ST_TEST_DSN"), reason="ST_TEST_DSN is not set")
async def test_screening_sql_is_bounded_by_date_and_preserves_adjustment_factors() -> None:
    pool = create_pool(os.environ["ST_TEST_DSN"])
    await pool.open()
    symbol = "900031.SH"
    try:
        async with pool.connection() as conn:
            await conn.execute(
                "INSERT INTO trade_market_stock_basic(symbol,name,exchange,list_status) "
                "VALUES(%s,'筛选测试','SH','L') ON CONFLICT DO NOTHING",
                (symbol,),
            )
            await conn.execute("DELETE FROM trade_market_kline_bar WHERE symbol=%s", (symbol,))
            for day in (DAY - timedelta(days=1), DAY, DAY + timedelta(days=1)):
                await conn.execute(
                    "INSERT INTO trade_market_kline_bar "
                    "(symbol,period,trade_date,open,high,low,close,volume,amount,source) "
                    "VALUES(%s,'day',%s,10,11,9,10,100,1000,'tushare')",
                    (symbol, day),
                )
            await conn.execute(
                "INSERT INTO trade_market_adj_factor(symbol,trade_date,factor) "
                "VALUES(%s,%s,2) ON CONFLICT DO NOTHING",
                (symbol, DAY),
            )
        data = await screening_store.batch(pool, [symbol], DAY, 2, True)
        assert [row["trade_date"] for row in data] == [DAY - timedelta(days=1), DAY]
        assert data[0]["factor"] is None and data[1]["factor"] == 2
        assert all(row["trade_date"] <= DAY for row in data)
    finally:
        async with pool.connection() as conn:
            for table in (
                "trade_market_kline_bar",
                "trade_market_adj_factor",
                "trade_market_stock_basic",
            ):
                await conn.execute(f"DELETE FROM {table} WHERE symbol=%s", (symbol,))
        await pool.close()
