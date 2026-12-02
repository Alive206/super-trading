"""Numeric and agent-loop checks for computed charts (no external model calls)."""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver
from pydantic import ValidationError

from agent.graph.nodes import build_graph
from agent.tools.chart_analysis import AnalysisRequest, build_artifact, indicator_series
from agent.tools.indicators import Bar, macd, rsi
from tests.test_graph_behaviour import TODAY, FakeIngest, _news


def bars(count: int = 100, constant: bool = False) -> list[Bar]:
    return [
        Bar(
            date(2026, 8, 1) + timedelta(days=i),
            100 if constant else 100 + i,
            102 if constant else 102 + i,
            98 if constant else 98 + i,
            100 if constant else 100 + i,
            1000 + i,
            adjusted=True,
        )
        for i in range(count)
    ]


def request(**kwargs: Any) -> AnalysisRequest:
    return AnalysisRequest.model_validate(
        {
            "symbol": "600519.SH",
            "scenario": "回撤检验",
            "thesis": "检验回撤与量价",
            "reason": "多指标相互验证",
            "indicators": ["RSI", "MACD"],
            "drawings": ["fibonacci"],
            **kwargs,
        }
    )


def test_series_match_existing_wilder_rsi_and_doubled_macd() -> None:
    data = bars()
    assert indicator_series(data, "RSI")[-1]["values"][-1] == pytest.approx(rsi(data))
    actual = [s["values"][-1] for s in indicator_series(data, "MACD")]
    assert actual == pytest.approx(macd(data))


@pytest.mark.parametrize(
    "name", ["MA", "EMA", "BOLL", "MACD", "RSI", "KDJ", "WR", "CCI", "ATR", "OBV", "VOL"]
)
def test_all_indicators_handle_flat_prices_and_missing_warmup(name: Any) -> None:
    result = indicator_series(bars(70, constant=True), name)
    assert all(len(s["values"]) == 70 for s in result)
    json.dumps(result, allow_nan=False)
    if name in {"MA", "BOLL", "RSI", "MACD", "ATR"}:
        assert result[0]["values"][0] is None


def test_fibonacci_result_is_same_geometry_as_frontend_and_direction_reverses() -> None:
    data = bars()
    chart = build_artifact(data, request(), "chart-r-1")
    drawing = chart["drawings"][0]
    first, last = [p["value"] for p in drawing["points"]]
    for level in drawing["levels"]:
        assert level["value"] == pytest.approx(last + (first - last) * level["ratio"])
    assert chart["adjust"] == "qfq"
    assert len(chart["bars"]) == len(chart["series"][0]["values"]) == 60
    descending = [
        Bar(
            b.trade_date,
            300 - b.open,
            300 - b.low,
            300 - b.high,
            300 - b.close,
            b.volume,
            adjusted=True,
        )
        for b in data
    ]
    reverse = build_artifact(descending, request(), "chart-r-2")["drawings"][0]
    assert reverse["points"][0]["value"] > reverse["points"][1]["value"]


def test_rejects_invalid_tools_prices_and_mixed_adjustment() -> None:
    with pytest.raises(ValidationError):
        request(indicators=["made_up"])
    with pytest.raises(ValueError):
        build_artifact([*bars(10), Bar(TODAY, 1, 2, 0, 1, 5)], request(), "x")
    short = build_artifact(bars(5), request(), "x")
    assert short["missing"]
    assert all("RSI" not in k for k in short["numbers"])


def test_model_selects_technical_subgraph_and_gets_observations() -> None:
    from agent.graph.runtime import RunContext
    from tests.react_fakes import standard_model
    async def run() -> None:
        saver = MemorySaver()
        graph = build_graph(saver)
        model = standard_model(["技术研究完成 [E6]。"], technical=True)
        cfg = {"configurable": {"thread_id": "chart-loop"}, "recursion_limit": 64}
        events = [payload async for mode, payload in graph.astream(
            {"question": "用斐波那契看回撤", "symbols": ["600519.SH"]}, cfg,
            context=RunContext(model, FakeIngest(bars_result=bars(), news_result=_news(3)),
                               "123", today=TODAY), stream_mode=["custom"],
        ) if mode == "custom"]
        charts = [e for e in events if e.get("type") == "chart"]
        assert len(charts) == 1
        assert charts[0]["drawings"][0]["name"] == "stFibonacci"
        state = (await graph.aget_state(cfg)).values
        assert len(state["chart_ids"]) == 1
        assert any(e["kind"] == "technical" for e in state["evidence"])
        # The tool schema's drawing names are fine; complete geometry/series must stay out.
        assert "'points':" not in repr(state) and "'series':" not in repr(state)
        assert {e.get("node") for e in events} >= {
            "technical.load", "technical.calculate", "technical.chart", "technical.receipt"}
        assert any("observations" in str(m.content) for m in model.inputs[-1]
                   if getattr(m, "type", "") == "tool")
    asyncio.run(run())
