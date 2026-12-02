from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pandas as pd  # type: ignore[import-untyped]
import pytest
from fastapi.testclient import TestClient

from ingest.datasource import insights as source
from ingest.datasource.errors import SourceError, SourceRateLimitedError
from ingest.main import app
from ingest.services import insights
from ingest.services.live import _cache, _cooldowns
from shared.settings import settings


@pytest.fixture(autouse=True)
def clear_cache() -> None:
    _cache.clear()
    _cooldowns.clear()


def test_sector_sort_keeps_negative_and_rejects_missing_numbers() -> None:
    frame = pd.DataFrame(
        [
            {"板块代码": "BK0001", "板块名称": "甲", "涨跌幅": -1.5, "最新价": 100},
            {"板块代码": "BK0002", "板块名称": "乙", "涨跌幅": 2.0, "最新价": 200},
            {"板块代码": "BK0003", "板块名称": "丙", "涨跌幅": float("nan"), "最新价": 0},
        ]
    )
    with patch("ingest.datasource.insights.ak.stock_board_industry_name_em", return_value=frame):
        result = source.sectors()
    assert [row["code"] for row in result] == ["BK0002", "BK0001"]
    assert result[1]["changePct"] == -1.5


def test_flow_sorts_deduplicates_and_preserves_yuan_and_zero() -> None:
    frame = pd.DataFrame(
        [
            {"日期": "2026-11-27", "主力净流入-净额": -100000000, "主力净流入-净占比": -1.2},
            {"日期": "2026-11-26", "主力净流入-净额": 0, "主力净流入-净占比": 0},
            {"日期": "2026-11-27", "主力净流入-净额": -200000000, "主力净流入-净占比": -2.4},
        ]
    )
    with patch(
        "ingest.datasource.insights.ak.stock_individual_fund_flow", return_value=frame
    ) as fn:
        result = source.stock_flows("600519.SH")
    fn.assert_called_once_with(stock="600519", market="sh")
    assert [p["date"] for p in result] == ["2026-11-26", "2026-11-27"]
    assert result[0]["value"] == 0
    assert result[1]["value"] == -200000000


async def test_flow_windows_use_decimal_and_missing_history_stays_null() -> None:
    points = [{"date": f"2026-11-{day:02d}", "value": 0.1, "ratio": 1.0} for day in range(1, 6)]
    with (
        patch.object(insights, "flows", new=AsyncMock(return_value=points)),
        patch.object(insights, "sector_flow", new=AsyncMock(return_value=None)),
    ):
        data = await insights.fund_flow("600519.SH")
    assert data["windows"] == [
        {"days": 1, "netAmount": 0.1, "netRatio": 1.0},
        {"days": 5, "netAmount": 0.5, "netRatio": None},
        {"days": 20, "netAmount": None, "netRatio": None},
    ]
    assert data["date"] == "2026-11-05"


async def test_partial_source_failure_retains_successful_flow() -> None:
    points = [{"date": "2026-11-27", "value": -5, "ratio": -1}]
    with (
        patch.object(insights, "flows", new=AsyncMock(return_value=points)),
        patch.object(insights, "sector_flow", new=AsyncMock(side_effect=SourceError("private"))),
    ):
        data = await insights.fund_flow("600519.SH")
    assert data["points"] == points
    assert data["sector"] is None
    assert data["errors"] == ["行业资金流暂不可用"]


async def test_stock_only_query_does_not_start_industry_queries() -> None:
    points = [{"date": "2026-12-01", "value": -100, "ratio": 0}]
    with (
        patch.object(insights, "flows", new=AsyncMock(return_value=points)),
        patch.object(insights, "sector_flow", new=AsyncMock()) as sector,
    ):
        data = await insights.fund_flow("603099.SH", include_sector=False)
    sector.assert_not_awaited()
    assert data["date"] == "2026-12-01"
    assert data["windows"][0]["netAmount"] == -100
    assert data["errors"] == []


async def test_slow_industry_does_not_discard_successful_stock_result() -> None:
    import asyncio

    async def slow(symbol: str) -> None:
        await asyncio.sleep(60)

    points = [{"date": "2026-12-01", "value": 0, "ratio": 0}]
    with (
        patch.object(insights, "flows", new=AsyncMock(return_value=points)),
        patch.object(insights, "sector_flow", new=slow),
        patch.object(insights, "SECTOR_BUDGET_SECONDS", 0.01),
    ):
        data = await asyncio.wait_for(insights.fund_flow("603099.SH"), 0.2)
    assert data["windows"][0]["netAmount"] == 0
    assert data["errors"] == ["行业资金流暂不可用"]


async def test_rate_limit_skips_retry_and_cools_across_symbols() -> None:
    with patch.object(source, "stock_flows", side_effect=SourceRateLimitedError("private")) as fn:
        for symbol in ("603099.SH", "600519.SH"):
            with pytest.raises(SourceRateLimitedError):
                await insights.flows(symbol)
    assert fn.call_count == 1


def test_adapter_preserves_explicit_provider_rate_limit() -> None:
    class Push2RateLimitError(Exception):
        pass

    with (
        patch("ingest.datasource.insights.ak.stock_individual_fund_flow",
              side_effect=Push2RateLimitError("private upstream detail")),
        pytest.raises(SourceRateLimitedError),
    ):
        source.stock_flows("603099.SH")


async def test_stock_budget_times_out_as_source_error_without_waiting_for_industry() -> None:
    import asyncio

    async def slow(symbol: str) -> list[dict[str, object]]:
        await asyncio.sleep(60)
        return []

    with (
        patch.object(insights, "flows", new=slow),
        patch.object(insights, "FLOW_TOTAL_SECONDS", 0.01),
        pytest.raises(SourceError),
    ):
        await asyncio.wait_for(insights.fund_flow("603099.SH", include_sector=False), 0.2)


def test_empty_flow_source_is_failure_not_cached_success() -> None:
    with (
        patch(
            "ingest.datasource.insights.ak.stock_individual_fund_flow", return_value=pd.DataFrame()
        ),
        pytest.raises(SourceError),
    ):
        source.stock_flows("603099.SH")


def test_stock_only_route_and_rate_limit_error_are_explicit() -> None:
    with patch.object(
        insights, "fund_flow", new=AsyncMock(side_effect=SourceRateLimitedError("private"))
    ) as fn:
        response = client.get("/internal/market/stocks/603099.SH/fund-flow?includeSector=false")
    fn.assert_awaited_once_with("603099.SH", include_sector=False)
    assert response.status_code == 503
    assert response.json()["code"] == 50301
    assert "限流" in response.json()["msg"] and "private" not in response.text


async def test_both_sources_fail_instead_of_returning_empty_success() -> None:
    with (
        patch.object(insights, "flows", new=AsyncMock(side_effect=SourceError("private"))),
        patch.object(insights, "sector_flow", new=AsyncMock(side_effect=SourceError("private"))),
        pytest.raises(SourceError),
    ):
        await insights.fund_flow("600519.SH")


def test_financials_preserve_source_units() -> None:
    frame = pd.DataFrame(
        [
            {
                "报告期": "2026-09-30",
                "营业总收入": "12.3亿",
                "净利润": "4000万",
                "基本每股收益": "0.56",
                "净资产收益率": "4.5%",
            }
        ]
    )
    with patch("ingest.datasource.insights.ak.stock_financial_abstract_ths", return_value=frame):
        rows = source.financials("600519.SH")
    assert rows[0]["revenue"] == "12.3亿"
    assert rows[0]["profit"] == "4000万"
    assert rows[0]["roe"] == "4.5%"
    assert rows[0]["revenueGrowth"] is None


client = TestClient(app, headers={"X-Internal-Secret": settings.internal_secret})


@pytest.mark.parametrize(
    "path",
    ["sectors", "sectors/BK0001/history", "600519.SH/fund-flow", "600519.SH/research/financials"],
)
def test_research_requires_internal_secret(path: str) -> None:
    assert TestClient(app).get(f"/internal/market/stocks/{path}").status_code == 401


@pytest.mark.parametrize(
    "path",
    ["sectors/nope/history", "bad/fund-flow", "bad/research/margin", "600519.SH/research/unknown"],
)
def test_research_validates_identifiers(path: str) -> None:
    assert client.get(f"/internal/market/stocks/{path}").status_code == 400


def test_route_maps_failure_to_503_without_private_error_text() -> None:
    with patch(
        "ingest.routers.insights.insights.fund_flow",
        new=AsyncMock(side_effect=SourceError("private endpoint")),
    ):
        response = client.get("/internal/market/stocks/600519.SH/fund-flow")
    assert response.status_code == 503
    assert response.json()["data"] is None
    assert "private" not in response.text


async def test_margin_uses_source_trade_date_and_does_not_guess_weekdays() -> None:
    with (
        patch.object(
            insights,
            "flows",
            new=AsyncMock(return_value=[{"date": "2026-11-27", "value": 1, "ratio": 1}]),
        ),
        patch.object(
            source,
            "margin",
            return_value=[{"code": "600519", "date": "2026-11-27", "financingBalance": 42}],
        ) as fn,
    ):
        data = await insights.table("600519.SH", "margin")
    fn.assert_called_once_with("SH", "2026-11-27")
    assert data["items"][0]["financingBalance"] == 42
