"""New evidence must reach the model with units, dates and explicit missing values."""

from __future__ import annotations

from datetime import date
from typing import Any

from agent.graph.nodes import SYSTEM_PROMPT, build_graph
from agent.graph.rules import critique
from agent.tools import evidence
from agent.tools.indicators import macd
from tests.test_graph_behaviour import TODAY, FakeIngest, _bars, _news


def test_technical_series_is_calculated_and_insufficient_windows_are_not_zero() -> None:
    bars = _bars(118, 60)
    item = evidence.technical("600403.SH", bars, "E1")
    assert item.numbers["ma5"] > 0
    assert item.numbers["ma60"] > 0
    assert "rsi14" in item.numbers and "MACD柱" in item.numbers
    assert "非实时量比" in item.text
    short = evidence.technical("600403.SH", bars[-2:], "E2")
    assert "ma5" not in short.numbers and "rsi14" not in short.numbers
    assert "样本不足" in short.text
    assert macd(bars[:20]) is None


def test_financial_display_units_are_parsed_without_inventing_missing_values() -> None:
    item = evidence.snapshot(
        "600403.SH",
        "financials",
        {
            "items": [
                {
                    "date": "2026-09-30",
                    "revenue": "12.3亿",
                    "profit": "4000万",
                    "eps": "0.56",
                    "roe": "4.5%",
                }
            ]
        },
        "E1",
    )
    assert item is not None
    assert item.numbers == {"revenue": 1230000000, "profit": 40000000, "eps": 0.56, "roe": 4.5}
    assert evidence.snapshot("600403.SH", "financials", {"items": []}, "E2") is None


def test_quote_does_not_fabricate_exchange_timestamp_or_zero_depth() -> None:
    item = evidence.snapshot(
        "600403.SH",
        "quote",
        {"price": 5.3, "bids": [{"level": 1, "price": 5.29, "volume": None}], "source": "tencent"},
        "E1",
    )
    assert item is not None and item.published is None
    assert "bids1_volume" not in item.numbers
    assert "不是交易所时间" in item.text


async def test_fetch_collects_technicals_quote_minutes_and_funds_and_preserves_news_url() -> None:
    class Enriched(FakeIngest):
        async def snapshot(self, symbol: str, kind: str, request_id: str) -> dict[str, Any]:
            assert request_id == "request"
            payloads: dict[str, dict[str, Any]] = {
                "quote": {"price": 5.3, "source": "tencent"},
                "intraday": {
                    "points": [{"price": 5.3, "average": 5.2, "time": 1795836600000}],
                    "source": "tencent",
                },
                "flows": {"date": "2026-11-28", "windows": [{"days": 1, "netAmount": -1000}]},
                "financials": {"items": []},
            }
            return payloads[kind]

    ingest = Enriched(bars_result=_bars(118, 60), news_result=_news(1))
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import MemorySaver

    from agent.graph.runtime import RunContext
    from tests.react_fakes import ScriptedModel
    model = ScriptedModel([AIMessage(content="", tool_calls=[
        {"name": name, "id": name, "args": {"symbol": "600403.SH"}}
        for name in ["get_bars", "get_stock_news", "get_quote", "get_intraday",
                     "get_fund_flow", "get_financials"]]), "研究完成。"])
    result = await build_graph(MemorySaver()).ainvoke(
        {"question": "研究", "symbols": ["600403.SH"]},
        {"configurable": {"thread_id": "evidence"}},
        context=RunContext(model, ingest, "request", today=TODAY),
    )
    items = result["evidence"]
    assert any("ma60" in item["numbers"] for item in items)
    assert any(item["numbers"].get("net1") == -1000 for item in items)
    assert any(item["numbers"].get("minute_price") == 5.3 for item in items)
    assert items[2]["url"] == "https://example.com/0"
    assert any("查询财务披露暂不可用" in note for note in result["notes"])
    assert "不输出 up/down/neutral" in SYSTEM_PROMPT


def test_critic_ignores_symbol_dates_and_indicator_periods_but_rejects_fake_prices() -> None:
    item = evidence.technical("600403.SH", _bars(118, 60), "E1")
    assert critique("600403.SH 2026-11-28 收盘 118 元，MA60 [E1]", [item], date(2026, 11, 28)).ok
    assert not critique("收盘 99999 元 [E1]", [item], TODAY).ok
    assert critique("成交量 0.1059 万股 [E1]", [item], TODAY).ok


async def test_ingest_client_keeps_adjustment_amount_and_internal_request_headers() -> None:
    import httpx

    from agent.clients.base import ServiceClient
    from agent.clients.ingest import IngestClient

    class Source:
        def next(self) -> str:
            return "127.0.0.1:8101"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.headers["x-internal-secret"] == "test-secret"
        assert request.headers["x-request-id"] == "req"
        if request.url.path.endswith("/bars"):
            assert request.url.params["limit"] == "120"
            data = {
                "adjusted": True,
                "bars": [
                    {
                        "date": "2026-11-28",
                        "open": 10,
                        "high": 11,
                        "low": 9,
                        "close": 10.5,
                        "volume": 100,
                        "amount": 1050,
                    }
                ],
            }
        else:
            if request.url.path.endswith("/fund-flow"):
                assert request.url.params["includeSector"] == "false"
                data = {"date": "2026-11-28", "windows": [], "errors": []}
            else:
                assert request.url.path.endswith("/quote")
                data = {"price": 10.5}
        return httpx.Response(200, json={"code": 0, "data": data})

    client = ServiceClient(
        "ingest", Source(), internal_secret="test-secret", transport=httpx.MockTransport(handler)
    )
    try:
        ingest = IngestClient(client)
        bars = await ingest.bars("600403.SH", 120, "req")
        assert bars[0].adjusted and bars[0].amount == 1050
        assert await ingest.snapshot("600403.SH", "quote", "req") == {"price": 10.5}
        assert (await ingest.snapshot("600403.SH", "flows", "req"))["date"] == "2026-11-28"
    finally:
        await client.aclose()
