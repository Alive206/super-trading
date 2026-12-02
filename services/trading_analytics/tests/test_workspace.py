"""Workspace contracts: normalize real provider shapes without live network requests."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock, patch

import pandas as pd  # type: ignore[import-untyped]
import pytest
from fastapi.testclient import TestClient

from ingest.datasource import workspace
from ingest.datasource.errors import SourceError
from ingest.main import app
from ingest.services.live import _cache
from shared.settings import settings


@pytest.fixture(autouse=True)
def clear_cache() -> None:
    _cache.clear()


def test_minute_bars_are_sorted_deduplicated_and_in_milliseconds_shares_yuan() -> None:
    frame = pd.DataFrame(
        [
            {
                "时间": "2026-11-27 10:00:00",
                "开盘": 10,
                "收盘": 11,
                "最高": 12,
                "最低": 9,
                "成交量": 12,
                "成交额": 12600,
            },
            {
                "时间": "2026-11-27 09:35:00",
                "开盘": 9,
                "收盘": 10,
                "最高": 11,
                "最低": 9,
                "成交量": 10,
                "成交额": 10000,
            },
        ]
    )
    with patch("ingest.datasource.workspace.ak.stock_zh_a_hist_min_em", return_value=frame) as fn:
        data = workspace.chart("600519.SH", "5m")
    fn.assert_called_once_with(symbol="600519", period="5", adjust="")
    assert data["bars"][0]["time"] == 1795743300000
    assert data["bars"][0]["volume"] == 1000
    assert data["bars"][0]["amount"] == 10000
    assert data["bars"][0]["date"] == "2026-11-27"
    assert data["bars"][0]["time"] < data["bars"][1]["time"]


def test_intraday_uses_latest_source_day_instead_of_wall_clock_weekend() -> None:
    frame = pd.DataFrame(
        [
            {
                "时间": f"2026-11-{day} 09:35:00",
                "开盘": 10,
                "收盘": 11,
                "最高": 12,
                "最低": 9,
                "成交量": 12,
                "成交额": 12600,
                "均价": 10.5,
            }
            for day in (26, 27)
        ]
    )
    with patch("ingest.datasource.workspace.ak.stock_zh_a_hist_min_em", return_value=frame):
        data = workspace.chart("600519.SH", "intraday")
    assert len(data["bars"]) == 1
    assert data["bars"][0]["date"] == "2026-11-27"


def test_index_requests_exact_exchange_without_fetching_all_index_codes() -> None:
    response = Mock()
    response.json.return_value = {
        "data": {"trends": ["2026-11-27 09:30:00,3400,3401,3402,3399,10,3401000,3401"]}
    }
    with patch("ingest.datasource.workspace.httpx.get", return_value=response) as get:
        result = workspace.chart("000001.SH", "intraday", index=True)
    assert get.call_args.kwargs["params"]["secid"] == "1.000001"
    assert get.call_args.kwargs["timeout"] == 7
    assert result["bars"][0]["close"] == 3401


@pytest.mark.parametrize("period,klt", [("day", 101), ("week", 102), ("5m", 5), ("60m", 60)])
def test_index_chart_preserves_the_requested_candle_period(period: str, klt: int) -> None:
    response = Mock()
    response.json.return_value = {"data": {"klines": []}}
    with patch("ingest.datasource.workspace.httpx.get", return_value=response) as get:
        workspace.chart("000001.SH", period, index=True)
    assert get.call_args.kwargs["params"]["klt"] == klt


def test_reports_are_paginated_and_only_allow_safe_provider_pdf_identifiers() -> None:
    response = Mock()
    response.json.return_value = {
        "hits": 81,
        "data": [
            {
                "infoCode": "AP20261127001",
                "title": "报告",
                "orgSName": "机构",
                "publishDate": "2026-11-27",
                "stockCode": "600519",
                "stockName": "贵州茅台",
            },
            {"infoCode": "../../evil", "title": "bad"},
        ],
    }
    with patch("ingest.datasource.workspace.httpx.get", return_value=response) as get:
        result = workspace.reports("stock", 2, 20, "600519.SH", "")
    assert get.call_args.kwargs["params"]["pageNo"] == 2
    assert get.call_args.kwargs["params"]["pageSize"] == 20
    assert get.call_args.kwargs["params"]["code"] == "600519"
    assert result["total"] == 81 and len(result["items"]) == 1
    assert result["items"][0]["url"] == "https://pdf.dfcfw.com/pdf/H3_AP20261127001_1.pdf"


client = TestClient(app, headers={"X-Internal-Secret": settings.internal_secret})


@pytest.mark.parametrize(
    "path",
    [
        "charts/600519.SH?period=2m",
        "charts/000001.SZ?index=true",
        "boards?kind=private",
        "boards/industry/not-a-board/members",
        "reports?page=0",
        "reports?pageSize=201",
        "reports?symbol=invalid",
        "ipos?page=-1",
        "profiles/invalid",
    ],
)
def test_workspace_validation_is_bounded(path: str) -> None:
    assert client.get(f"/internal/market/workspace/{path}").status_code == 400


@pytest.mark.parametrize(
    "path", ["boards", "reports", "ipos", "charts/000001.SH?index=true", "profiles/600519.SH"]
)
def test_workspace_requires_internal_auth(path: str) -> None:
    assert TestClient(app).get(f"/internal/market/workspace/{path}").status_code == 401


def test_upstream_failure_is_503_and_does_not_expose_private_error() -> None:
    with patch(
        "ingest.routers.workspace._cached", new=AsyncMock(side_effect=SourceError("private"))
    ):
        response = client.get("/internal/market/workspace/reports")
    assert response.status_code == 503
    assert response.json()["data"] is None
    assert "private" not in response.text
