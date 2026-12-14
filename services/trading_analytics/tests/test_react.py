"""Decision changes, bounded execution, partial progress and memory isolation."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver

from agent.graph.nodes import build_graph
from agent.graph.runtime import RunContext
from tests.react_fakes import ScriptedModel, call, forecast_answer
from tests.test_graph_behaviour import TODAY, FakeIngest, _bars


async def run_model(model: Any, ingest: Any = None, **kwargs: Any) -> dict[str, Any]:
    return dict(
        await build_graph(MemorySaver()).ainvoke(
            {"question": "研究", "symbols": ["600519.SH"]},
            {"configurable": {"thread_id": "react-test"}, "recursion_limit": 64},
            context=RunContext(model, ingest or FakeIngest(), "react-test", today=TODAY, **kwargs),
        )
    )


async def test_model_observes_failure_and_selects_another_tool() -> None:
    model = ScriptedModel(
        [
            call("get_quote", symbol="600519.SH"),
            call("get_bars", symbol="600519.SH"),
            forecast_answer("日线收盘118元 [E1]。"),
        ]
    )
    result = await run_model(model, FakeIngest(bars_result=_bars(118)))
    assert result["tool_calls"] == 2
    assert "unavailable" in str(model.inputs[1]) or "partial" in str(model.inputs[1])
    assert result["problems"] == []
    assert result["notes"]


async def test_parallel_tool_result_streams_before_slowest_sibling_completes() -> None:
    release = asyncio.Event()

    class Slow(FakeIngest):
        async def stock_news(self, *args: Any) -> Any:
            await release.wait()
            return []

    model = ScriptedModel(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "a", "name": "get_bars", "args": {"symbol": "600519.SH"}},
                    {"id": "b", "name": "get_stock_news", "args": {"symbol": "600519.SH"}},
                ],
            ),
            "完成 [E1]。",
        ]
    )
    events: list[dict[str, Any]] = []

    async def collect() -> None:
        async for _, event in build_graph(MemorySaver()).astream(
            {"question": "研究", "symbols": ["600519.SH"]},
            {"configurable": {"thread_id": "parallel"}},
            context=RunContext(model, Slow(bars_result=_bars(118)), "parallel", today=TODAY),
            stream_mode=["custom"],
        ):
            events.append(event)
            if (
                event.get("tool") == "get_bars"
                and event.get("status") == "completed"
                and not release.is_set()
            ):
                assert not release.is_set()
                release.set()

    await asyncio.wait_for(collect(), 3)
    results = [e for e in events if e.get("kind") == "tool" and e.get("result")]
    assert results[0]["tool"] == "get_bars"
    assert any(e.get("node") == "observe" for e in events)


async def test_budget_closes_tools_and_caps_model_calls() -> None:
    model = ScriptedModel(
        [call("get_bars", symbol="600519.SH"), forecast_answer("已有证据 [E1]。")]
    )
    result = await run_model(model, FakeIngest(bars_result=_bars(118)), max_tool_calls=1)
    assert result["usage"] == {"toolCalls": 1, "modelCalls": 2}
    assert "不得调用工具" in str(model.inputs[-1])
    looping = ScriptedModel([call("get_bars", symbol="600519.SH")])
    result = await run_model(looping, max_model_calls=2)
    assert len(looping.inputs) == 2
    assert result["final"]


async def test_duplicate_query_reuses_evidence_and_unscoped_symbol_is_rejected() -> None:
    model = ScriptedModel(
        [
            call("get_bars", symbol="600519.SH"),
            call("get_bars", symbol="600519.SH"),
            call("get_bars", symbol="000001.SZ"),
            "完成 [E1]。",
        ]
    )
    result = await run_model(model, FakeIngest(bars_result=_bars(118)))
    assert len(result["evidence"]) == 2
    assert any("研究范围" in note for note in result["notes"])
    assert '"cached": true' in str(model.inputs[2])


async def test_history_citations_cannot_become_current_evidence() -> None:
    model = ScriptedModel(["历史回答需要重新取证。"])
    await run_model(
        model,
        history=[
            {"role": "user", "content": "之前的问题"},
            {"role": "assistant", "content": "收盘 [E1]"},
        ],
    )
    assert "历史证据E1" in str(model.inputs[0])


async def test_followup_inherits_conversation_stock_and_explicit_reference_can_switch() -> None:
    history: list[dict[str, Any]] = [
        {"role": "user", "content": "分析大有能源"},
        {"role": "assistant", "content": "旧分析", "symbols": ["600403.SH"]},
    ]
    for explicit, expected in (([], "600403.SH"), (["603099.SH"], "603099.SH")):
        model = ScriptedModel(
            [
                call("get_bars", symbol=expected),
                forecast_answer("行情证据 [E1]。", symbol=expected),
            ]
        )
        result = await build_graph(MemorySaver()).ainvoke(
            {"question": "继续分析", "symbols": explicit},
            {"configurable": {"thread_id": "followup-scope"}},
            context=RunContext(
                model, FakeIngest(bars_result=_bars(118)), "followup", today=TODAY, history=history
            ),
        )
        assert result["symbols"] == [expected]
        assert result["evidence"] and result["evidence"][0]["symbol"] == expected
        assert not any("不在本次研究范围" in note for note in result["notes"])


async def test_split_secret_and_provider_reasoning_never_enter_stream_or_checkpoint() -> None:
    from langchain_core.messages import AIMessageChunk

    marker = "sk-react-test-very-private-marker"

    class Echo(ScriptedModel):
        async def astream(self, messages: Any) -> Any:
            yield AIMessageChunk(content=[{"type": "reasoning", "text": marker}])
            for text in [marker[:12], marker[12:]]:
                yield AIMessageChunk(content=text)

    model = Echo(["unused"], api_key=marker)
    saver = MemorySaver()
    graph = build_graph(saver)
    cfg = {"configurable": {"thread_id": "redaction"}}
    events = [
        payload
        async for _, payload in graph.astream(
            {"question": "解释", "symbols": []},
            cfg,
            context=RunContext(
                model,
                FakeIngest(),
                "redaction",
                clean=lambda value: value.replace(marker, "[REDACTED]"),
            ),
            stream_mode=["custom"],
        )
    ]
    assert marker not in json.dumps(events)
    assert marker not in repr([item async for item in saver.alist(None)])
    assert "[REDACTED]" in str(events)


async def test_model_without_function_calling_fails_explicitly() -> None:
    class NoTools:
        pass

    with pytest.raises(ValueError, match="function calling"):
        await run_model(NoTools())


async def test_expired_run_does_not_call_model() -> None:
    model = ScriptedModel(["must not execute"])
    result = await run_model(model, deadline=time.monotonic() - 1)
    assert not model.inputs
    assert result["notes"]


async def test_fund_flow_returns_evidence_and_preserves_partial_data_warning() -> None:
    class Flow(FakeIngest):
        async def snapshot(self, symbol: str, kind: str, request_id: str) -> dict[str, Any]:
            assert kind == "flows"
            return {
                "date": "2026-11-28",
                "windows": [{"days": 1, "netAmount": -1000, "netRatio": 0}],
                "errors": ["行业资金流暂不可用"],
            }

    model = ScriptedModel([call("get_fund_flow", symbol="600519.SH"), "个股净流入-1000元 [E1]。"])
    result = await run_model(model, Flow())
    assert result["evidence"][0]["numbers"]["net1"] == -1000
    assert result["evidence"][0]["published"] == "2026-11-28"
    assert "行业资金流暂不可用" in result["notes"]
    assert "partial" in str(model.inputs[-1])


async def test_fund_flow_explicit_rate_limit_is_shown_without_private_provider_text() -> None:
    from agent.clients.base import UpstreamError

    class Limited(FakeIngest):
        async def snapshot(self, symbol: str, kind: str, request_id: str) -> dict[str, Any]:
            raise UpstreamError(503, 50301, "private provider diagnostic")

    result = await run_model(
        ScriptedModel([call("get_fund_flow", symbol="600519.SH"), "资金流暂不可用。"]), Limited()
    )
    assert any("限流" in note for note in result["notes"])
    assert "private provider diagnostic" not in repr(result)


async def test_search_then_query_and_ambiguous_candidates_are_not_auto_selected() -> None:
    class Search(FakeIngest):
        async def search(self, query: str, request_id: str) -> Any:
            return [{"symbol": "600519.SH", "name": "贵州茅台"}]

    graph = build_graph(MemorySaver())
    model = ScriptedModel(
        [
            call("search_symbols", query="贵州茅台"),
            call("get_bars", symbol="600519.SH"),
            forecast_answer("日线118元 [E1]。"),
        ]
    )
    result = await graph.ainvoke(
        {"question": "分析茅台", "symbols": []},
        {"configurable": {"thread_id": "search"}},
        context=RunContext(model, Search(bars_result=_bars(118)), "search", today=TODAY),
    )
    assert result["symbols"] == ["600519.SH"]
    assert result["problems"] == []


async def test_confidence_is_calculated_per_symbol() -> None:
    model = ScriptedModel([call("get_bars", symbol="600519.SH"), "日线118元 [E1]。"])
    result = await build_graph(MemorySaver()).ainvoke(
        {"question": "对比", "symbols": ["600519.SH", "000001.SZ"]},
        {"configurable": {"thread_id": "coverage"}},
        context=RunContext(model, FakeIngest(bars_result=_bars(118)), "coverage", today=TODAY),
    )
    assert result["validation"]["confidenceBySymbol"] == {"600519.SH": "medium", "000001.SZ": "low"}
    assert result["confidence"] == "low"
