"""Real adapter parsing and service/HTTP contracts; sources are mocked, no live network."""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from unittest.mock import AsyncMock, patch

import pandas as pd  # type: ignore[import-untyped]
import pytest
from fastapi.testclient import TestClient

from ingest.datasource import live as source
from ingest.datasource.errors import SourceError
from ingest.main import app
from ingest.services import live
from ingest.timeutil import TZ
from shared.settings import settings


def millis(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=TZ).timestamp() * 1000)


def point(text: str) -> dict[str, object]:
    return {"time": millis(text), "price": 10.5, "average": 10.2, "volume": 1200, "amount": 12600}


@pytest.fixture(autouse=True)
def clear_cache() -> None:
    live._cache.clear()
    live._cooldowns.clear()


def test_minutes_sort_deduplicate_filter_sessions_and_convert_units() -> None:
    def row(text: str, close: float = 10.5) -> dict[str, object]:
        return {"时间": text, "收盘": close, "均价": 10.2, "成交量": 12, "成交额": 12600}

    frame = pd.DataFrame(
        [
            row("2026-11-27 13:00:00"),
            row("2026-11-27 09:30:00"),
            row("2026-11-27 09:30:00", 10.6),
            row("2026-11-27 12:00:00"),
            row("2026-11-27 15:01:00"),
            row("2026-11-27 10:00:00", float("nan")),
            row("2026-11-27 10:01:00", 0),
        ]
    )
    with patch("ingest.datasource.live.ak.stock_zh_a_hist_min_em", return_value=frame) as mocked:
        points = source.minutes("600519.SH")
    mocked.assert_called_once_with(symbol="600519", period="1", adjust="")
    assert [p["time"] for p in points] == [
        millis("2026-11-27 09:30:00"),
        millis("2026-11-27 13:00:00"),
    ]
    assert points[0]["price"] == 10.6
    assert points[0]["volume"] == 1200
    assert points[0]["amount"] == 12600


async def test_latest_trading_date_not_calendar_date_and_historical_selection() -> None:
    points = [point("2026-11-26 15:00:00"), point("2026-11-27 09:30:00")]
    with patch("ingest.datasource.public_live.tencent_minutes", return_value=points) as mocked:
        latest = await live.intraday("600519.SH")
        previous = await live.intraday("600519.SH", date(2026, 11, 26))
        missing = await live.intraday("600519.SH", date(2026, 11, 20))
    assert latest["date"] == "2026-11-27"
    assert latest["availableDates"] == ["2026-11-26", "2026-11-27"]
    assert latest["points"] == [points[1]]
    assert previous["points"] == [points[0]]
    assert missing["points"] == []
    mocked.assert_called_once()


def test_snapshot_missing_depth_is_null_and_shares_are_not_multiplied_twice() -> None:
    frame = pd.DataFrame(
        {
            "item": ["最新", "昨收", "总手", "金额", "buy_1", "buy_1_vol", "sell_1", "sell_1_vol"],
            "value": [10.5, 10, 120, 126000, 10.49, 1200, 0, float("nan")],
        }
    )
    with patch("ingest.datasource.live.ak.stock_bid_ask_em", return_value=frame):
        data = source.quote("600519.SH")
    assert data["volume"] == 12000
    assert data["bids"][0] == {"level": 1, "price": 10.49, "volume": 1200}
    assert data["asks"][0] == {"level": 1, "price": None, "volume": None}
    assert len(data["bids"]) == len(data["asks"]) == 5
    assert data["fetchedAt"] > 1_000_000_000_000


async def test_cache_coalesces_concurrent_requests_and_expires() -> None:
    mocked = AsyncMock(return_value=[point("2026-11-27 09:30:00")])
    with patch.object(live, "call_with_retry", new=mocked):
        await asyncio.gather(*(live.intraday("600519.SH") for _ in range(5)))
        assert mocked.await_count == 1
        with patch("ingest.services.live.time.monotonic", return_value=float("inf")):
            await live.intraday("600519.SH")
        assert mocked.await_count == 2


async def test_source_failure_is_not_cached() -> None:
    mocked = AsyncMock(side_effect=[SourceError("unavailable"), []])
    with patch.object(live, "call_with_retry", new=mocked):
        with pytest.raises(SourceError):
            await live._cached("test", list)
        assert await live._cached("test", list) == []
    assert mocked.await_count == 2


client = TestClient(app, headers={"X-Internal-Secret": settings.internal_secret})


def test_intraday_http_envelope_and_date_parameter() -> None:
    data = {
        "symbol": "600519.SH",
        "date": "2026-11-27",
        "availableDates": ["2026-11-27"],
        "points": [point("2026-11-27 09:30:00")],
        "source": "akshare/eastmoney",
    }
    mocked = AsyncMock(return_value=data)
    with patch("ingest.routers.stocks.live.intraday", new=mocked):
        response = client.get("/internal/market/stocks/600519.SH/intraday?date=2026-11-27")
    assert response.status_code == 200
    assert response.json() == {"code": 0, "msg": "ok", "data": data}
    mocked.assert_awaited_once_with("600519.SH", date(2026, 11, 27))


@pytest.mark.parametrize("suffix", ["intraday", "quote"])
def test_routes_reject_invalid_symbol(suffix: str) -> None:
    assert client.get(f"/internal/market/stocks/not-a-symbol/{suffix}").status_code == 400


def test_route_rejects_invalid_date() -> None:
    assert client.get("/internal/market/stocks/600519.SH/intraday?date=wrong").status_code == 400


@pytest.mark.parametrize("path", ["600519.SH/intraday", "600519.SH/quote", "indices"])
def test_routes_require_internal_secret(path: str) -> None:
    response = TestClient(app).get(f"/internal/market/stocks/{path}")
    assert response.status_code == 401


@pytest.mark.parametrize(
    "method,path",
    [("intraday", "600519.SH/intraday"), ("quote", "600519.SH/quote"), ("indices", "indices")],
)
def test_source_failure_returns_503_without_exposing_internal_exception(
    method: str, path: str
) -> None:
    failing = AsyncMock(side_effect=SourceError("private"))
    with patch(f"ingest.routers.stocks.live.{method}", new=failing):
        response = client.get(f"/internal/market/stocks/{path}")
    assert response.status_code == 503
    assert response.json()["data"] is None
    assert "private" not in response.text
