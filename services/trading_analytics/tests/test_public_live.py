"""Provider payloads, units, failover and cooldowns; no external requests."""

from __future__ import annotations

from typing import Any
from unittest.mock import Mock, patch

import httpx
import pytest

from ingest.datasource import public_live as source
from ingest.datasource.errors import SourceError
from ingest.services import live
from shared.timeouts import MARKET_SOURCE_SECONDS


@pytest.fixture(autouse=True)
def clear_cache() -> None:
    live._cache.clear()
    live._cooldowns.clear()


def response(payload: Any) -> Mock:
    return Mock(json=Mock(return_value=payload))


def test_tencent_minutes_convert_cumulative_totals_and_reset_each_day() -> None:
    payload = {
        "code": 0,
        "data": {
            "sz000530": {
                "data": [
                    {
                        "date": "20261130",
                        "data": [
                            "0931 11 30 32000",
                            "0930 10 10 10000",
                            "0930 10 10 10000",
                            "1200 11 30 32000",
                            "1530 11 35 37500",
                        ],
                    },
                    {"date": "20261127", "data": ["0930 9 5 4500"]},
                ]
            }
        },
    }
    with patch("ingest.datasource.public_live.httpx.get", return_value=response(payload)) as get:
        rows = source.tencent_minutes("000530.SZ")
    assert len(rows) == 3
    assert [row["volume"] for row in rows] == [500, 1000, 2000]
    assert [row["amount"] for row in rows] == [4500, 10000, 22000]
    assert rows[-1]["average"] == pytest.approx(32000 / 3000)
    assert rows[0]["time"] < rows[1]["time"] < rows[2]["time"]
    assert get.call_args.kwargs["params"] == {"code": "sz000530"}
    assert get.call_args.kwargs["timeout"] == MARKET_SOURCE_SECONDS


@pytest.mark.parametrize(
    "payload",
    [
        {"code": 1},
        {"code": 0, "data": {}},
        {"code": 0, "data": {"sz000530": {"data": []}}},
        {
            "code": 0,
            "data": {
                "sz000530": {
                    "data": [
                        {
                            "date": "20261130",
                            "data": [
                                "0930 10 10 10000",
                                "0931 10 9 9000",
                            ],
                        }
                    ]
                }
            },
        },
    ],
)
def test_tencent_rejects_empty_malformed_and_regressing_totals(payload: Any) -> None:
    with (
        patch("ingest.datasource.public_live.httpx.get", return_value=response(payload)),
        pytest.raises(SourceError),
    ):
        source.tencent_minutes("000530.SZ")


def test_sina_minutes_are_already_per_minute_shares_and_yuan() -> None:
    rows = [
        {"day": "2026-11-30 09:32:00", "close": "11", "volume": "200", "amount": "2200"},
        {"day": "2026-11-30 09:31:00", "close": "10", "volume": "100", "amount": "1000"},
    ]
    with patch("ingest.datasource.public_live.httpx.get", return_value=response(rows)) as get:
        points = source.sina_minutes("000530.SZ")
    assert [point["volume"] for point in points] == [100, 200]
    assert [point["amount"] for point in points] == [1000, 2200]
    assert all(point["average"] is None for point in points)
    assert get.call_args.kwargs["headers"]["Referer"] == "https://finance.sina.com.cn/"


@pytest.mark.parametrize("sina", [False, True])
def test_quote_mapping_depth_units_and_missing_prices(sina: bool) -> None:
    fields = ["0"] * 50
    if sina:
        fields[0:6] = ["冰山冷热", "10", "10", "11", "12", "9"]
        fields[8:12] = ["300", "3300", "200", "10.99"]
        fields[20:22] = ["400", "11.01"]
        text = 'var hq_str_sz000530="' + ",".join(fields) + '";'
    else:
        fields[0:7] = ["51", "冰山冷热", "000530", "11", "10", "10", "3"]
        fields[9:11] = ["10.99", "2"]
        fields[19:21] = ["11.01", "4"]
        fields[33:35], fields[37] = ["12", "9"], "0.33"
        text = 'v_sz000530="' + "~".join(fields) + '";'
    with patch(
        "ingest.datasource.public_live.httpx.get", return_value=Mock(content=text.encode("gb18030"))
    ):
        data = (source.sina_quote if sina else source.tencent_quote)("000530.SZ")
    assert data["volume"] == 300
    assert data["amount"] == 3300
    assert data["price"] == 11 and data["previousClose"] == 10
    assert data["change"] == 1 and data["changePct"] == 10
    assert data["bids"][0] == {"level": 1, "price": 10.99, "volume": 200}
    assert data["asks"][0] == {"level": 1, "price": 11.01, "volume": 400}
    assert data["asks"][1] == {"level": 2, "price": None, "volume": None}


def test_quote_metrics_use_tencent_units_and_precise_turnover_amount() -> None:
    fields = ["0"] * 58
    fields[2:7] = ["603099", "32.10", "31.00", "31.00", "128173"]
    fields[37:40] = ["40631", "4.71", "72.93"]
    fields[44:46] = ["87.43", "87.43"]
    fields[49], fields[57] = "1.33", "40631.0501"
    text = 'v_sh603099="' + "~".join(fields) + '";'
    with patch(
        "ingest.datasource.public_live.httpx.get", return_value=Mock(content=text.encode("gb18030"))
    ):
        data = source.tencent_quote("603099.SH")
    assert data["turnoverRate"] == 4.71 and data["pe"] == 72.93
    assert data["volumeRatio"] == 1.33
    assert data["marketCap"] == data["floatMarketCap"] == pytest.approx(8743000000)
    assert data["amount"] == pytest.approx(406310501)
    assert data["average"] == pytest.approx(406310501 / 12817300)


def test_http_errors_are_wrapped_without_leaking_response() -> None:
    with (
        patch("ingest.datasource.public_live.httpx.get", side_effect=httpx.ReadTimeout("private")),
        pytest.raises(SourceError, match="HTTP request failed"),
    ):
        source.tencent_quote("000530.SZ")


async def test_fallback_reports_real_source_and_cools_failed_provider_across_symbols() -> None:
    points = [{"time": 1796002200000, "price": 11, "average": None, "volume": 100, "amount": 1100}]
    with (
        patch.object(source, "tencent_minutes", side_effect=SourceError("unavailable")) as primary,
        patch.object(source, "sina_minutes", return_value=points) as fallback,
        patch("ingest.datasource.live.minutes") as eastmoney,
    ):
        result = await live.intraday("000530.SZ")
        await live.intraday("600519.SH")
        assert result["source"] == "sina" and result["points"] == points
        assert primary.call_count == 1 and fallback.call_count == 2
        eastmoney.assert_not_called()
        live._cache.clear()
        with patch(
            "ingest.services.live.time.monotonic",
            return_value=live._cooldowns["minutes:tencent"] + 1,
        ):
            await live.intraday("000530.SZ")
        assert primary.call_count == 2


async def test_all_fail_and_cooldowns_prevent_repeated_upstream_requests() -> None:
    with (
        patch.object(source, "tencent_quote", side_effect=SourceError("a")) as tencent,
        patch.object(source, "sina_quote", side_effect=SourceError("b")) as sina,
        patch("ingest.datasource.live.quote", side_effect=SourceError("c")) as eastmoney,
    ):
        for _ in range(2):
            with pytest.raises(SourceError):
                await live.quote("000530.SZ")
        assert tencent.call_count == sina.call_count == eastmoney.call_count == 1


async def test_indices_fallback_is_cached() -> None:
    items = [{"symbol": "000001.SH", "name": "上证指数", "price": 3600, "changePct": 1}]
    with (
        patch.object(source, "tencent_indices", side_effect=SourceError("a")),
        patch.object(source, "sina_indices", return_value=items) as fallback,
    ):
        assert await live.indices() == items
        assert await live.indices() == items
        fallback.assert_called_once()


@pytest.mark.parametrize("sina", [False, True])
def test_index_payloads_match_symbols_and_require_complete_prices(sina: bool) -> None:
    text = ""
    for symbol, _ in source.INDEXES:
        code = symbol[-2:].lower() + symbol[:6]
        if sina:
            fields = ["指数", "3500", "3500", "3600"]
            text += f'var hq_str_{code}="' + ",".join(fields) + '";'
        else:
            fields = ["0"] * 33
            fields[3:5] = ["3600", "3500"]
            text += f'v_{code}="' + "~".join(fields) + '";'
    fn = source.sina_indices if sina else source.tencent_indices
    with patch(
        "ingest.datasource.public_live.httpx.get", return_value=Mock(content=text.encode("gb18030"))
    ):
        rows = fn()
    assert len(rows) == 3
    assert [row["symbol"] for row in rows] == [symbol for symbol, _ in source.INDEXES]
    assert all(row["changePct"] == pytest.approx(100 / 35) for row in rows)
    with (
        patch("ingest.datasource.public_live.httpx.get", return_value=Mock(content=b"")),
        pytest.raises(SourceError),
    ):
        fn()


async def test_minute_outage_does_not_disable_quotes_from_same_provider() -> None:
    with (
        patch.object(source, "tencent_minutes", side_effect=SourceError("a")),
        patch.object(source, "sina_minutes", return_value=[{"time": 1796002200000}]),
        patch.object(source, "tencent_quote", return_value={"price": 11}) as quote,
    ):
        await live.intraday("000530.SZ")
        assert await live.quote("000530.SZ") == {"price": 11}
        quote.assert_called_once()
