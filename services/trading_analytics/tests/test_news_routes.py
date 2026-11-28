"""Route tests for the news endpoints. The service layer is mocked; no network call is made."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from ingest.datasource.errors import SourceError
from ingest.datasource.news import HotStock, NewsItem
from ingest.main import app
from shared.internal_auth import HEADER_SECRET
from shared.settings import settings

# 内部接口要求 X-Internal-Secret。conftest.py 固定了测试密钥，这里直接使用。
client = TestClient(app, headers={HEADER_SECRET: settings.internal_secret})


def test_stock_news_maps_fields() -> None:
    item = NewsItem(
        title="标题",
        summary="摘要",
        published_at=datetime(2026, 11, 27, 17, 43, 0),
        source="证券时报",
        url="https://example.com/a",
    )
    with patch("ingest.routers.news.news.stock_news", new=AsyncMock(return_value=[item])):
        resp = client.get("/internal/market/news/stocks/600519.SH?limit=5")

    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["symbol"] == "600519.SH"
    assert body["data"]["items"] == [
        {
            "title": "标题",
            "summary": "摘要",
            "publishedAt": "2026-11-27 17:43:00",
            "source": "证券时报",
            "url": "https://example.com/a",
        }
    ]


def test_stock_news_rejects_bad_symbol_before_calling_source() -> None:
    mocked = AsyncMock(return_value=[])
    with patch("ingest.routers.news.news.stock_news", new=mocked):
        resp = client.get("/internal/market/news/stocks/not-a-symbol")

    assert resp.status_code == 400
    assert resp.json()["code"] == 40000
    mocked.assert_not_called()


def test_stock_news_source_failure_is_503_not_empty_list() -> None:
    # 数据源失败必须明确返回不可用，不能返回空列表，否则调用方会把故障当成“没有新闻”。
    failing = AsyncMock(side_effect=SourceError("eastmoney down"))
    with patch("ingest.routers.news.news.stock_news", new=failing):
        resp = client.get("/internal/market/news/stocks/600519.SH")

    assert resp.status_code == 503
    assert resp.json()["code"] == 50300
    assert resp.json()["data"] is None


def test_hot_maps_fields() -> None:
    row = HotStock(rank=1, symbol="600410.SH", name="华胜天成", last_price=20.9, change_pct=10.0)
    with patch("ingest.routers.news.news.hot_stocks", new=AsyncMock(return_value=[row])):
        resp = client.get("/internal/market/news/hot?limit=3")

    assert resp.status_code == 200
    assert resp.json()["data"]["items"] == [
        {"rank": 1, "symbol": "600410.SH", "name": "华胜天成", "lastPrice": 20.9, "changePct": 10.0}
    ]


def test_hot_source_failure_is_503() -> None:
    failing = AsyncMock(side_effect=SourceError("rank down"))
    with patch("ingest.routers.news.news.hot_stocks", new=failing):
        resp = client.get("/internal/market/news/hot")

    assert resp.status_code == 503


def test_limit_is_bounded() -> None:
    resp = client.get("/internal/market/news/hot?limit=999")
    assert resp.status_code == 400
