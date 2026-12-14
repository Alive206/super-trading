"""Exercise the real LangChain/OpenAI serializer against a local HTTP transport."""

from __future__ import annotations

import json
from typing import Any, cast

import httpx
from langchain_core.messages import HumanMessage, ToolMessage

from agent.clients.llm import build_chat_model
from agent.clients.user import LLMConfig
from agent.graph.nodes import message_text
from agent.tools.chart_analysis import AnalysisRequest
from tests.react_fakes import forecast_answer
from tests.test_chart_analysis import request
from tests.test_llm_safety import _resolver


def response(output: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": "resp_test",
        "object": "response",
        "created_at": 1,
        "model": "test-model",
        "status": "completed",
        "output": output,
        "usage": {"input_tokens": 10, "output_tokens": 3, "total_tokens": 13},
    }


async def test_responses_function_call_roundtrip_and_text_delta() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/v1/responses"
        body = json.loads(req.content)
        bodies.append(body)
        assert body["store"] is False
        if not body.get("stream"):
            assert body["tools"][0]["type"] == "function"
            assert body["tools"][0]["name"] == "AnalysisRequest"
            return httpx.Response(
                200,
                json=response(
                    [
                        {
                            "type": "function_call",
                            "id": "fc_1",
                            "call_id": "call_1",
                            "name": "AnalysisRequest",
                            "arguments": request().model_dump_json(),
                            "status": "completed",
                        }
                    ]
                ),
            )
        assert any(item.get("type") == "function_call_output" for item in body["input"])
        item = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": "已分析", "annotations": []}],
        }
        events: list[dict[str, Any]] = [
            {"type": "response.created", "response": response([])},
            {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {**item, "content": [], "status": "in_progress"},
            },
            {
                "type": "response.content_part.added",
                "item_id": "msg_1",
                "output_index": 0,
                "content_index": 0,
                "part": {"type": "output_text", "text": "", "annotations": []},
            },
            {
                "type": "response.output_text.delta",
                "item_id": "msg_1",
                "output_index": 0,
                "content_index": 0,
                "delta": "已分析",
            },
            {"type": "response.output_item.done", "output_index": 0, "item": item},
            {"type": "response.completed", "response": response([item])},
        ]
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text="".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events),
        )

    cfg = LLMConfig(
        base_url="https://example.com/v1",
        api_key="sk-transport-test",
        model_main="test-model",
        model_fast="test-model",
        source="user",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        model = build_chat_model(cfg, "test-model", resolve=_resolver("93.184.216.34"))
        model.http_async_client = client
        # Build the OpenAI async root with the same mock transport.
        from openai import AsyncOpenAI

        model.root_async_client = AsyncOpenAI(
            api_key=cfg.api_key, base_url=cfg.base_url, http_client=cast(Any, client), max_retries=0
        )
        bound = model.bind_tools([AnalysisRequest])
        messages: list[Any] = [HumanMessage(content="用斐波那契分析回撤")]
        reply = await bound.ainvoke(messages, tool_choice="required")
        assert reply.tool_calls[0]["args"]["symbol"] == "600519.SH"
        messages.extend([reply, ToolMessage(content="工具已完成", tool_call_id="call_1")])
        text = "".join([message_text(chunk.content) async for chunk in model.astream(messages)])
        assert text == "已分析"
        assert len(bodies) == 2 and bodies[1]["stream"] is True


def test_responses_content_does_not_leak_reasoning_or_function_arguments() -> None:
    assert (
        message_text(
            [
                {"type": "reasoning", "text": "hidden"},
                {"type": "function_call", "arguments": "hidden"},
                {"type": "text", "text": "visible"},
            ]
        )
        == "visible"
    )


async def test_real_responses_stream_drives_react_tool_loop() -> None:
    from langgraph.checkpoint.memory import MemorySaver
    from openai import AsyncOpenAI

    from agent.graph.nodes import build_graph
    from agent.graph.runtime import RunContext
    from tests.test_graph_behaviour import TODAY, FakeIngest, _bars

    bodies: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        bodies.append(body)
        assert req.url.path == "/v1/responses" and body["stream"] and body["store"] is False
        item: dict[str, Any]
        events: list[dict[str, Any]]
        if len(bodies) == 1:
            item = {"id": "fc_native", "type": "function_call", "call_id": "native_abc",
                    "name": "get_bars", "arguments": '{"symbol":"600519.SH"}',
                    "status": "completed"}
            events = [
                {"type": "response.created", "response": response([])},
                {"type": "response.output_item.added", "output_index": 0,
                 "item": {**item, "arguments": "", "status": "in_progress"}},
                {"type": "response.function_call_arguments.delta", "output_index": 0,
                 "item_id": "fc_native", "delta": item["arguments"]},
                {"type": "response.output_item.done", "output_index": 0, "item": item},
                {"type": "response.completed", "response": response([item])},
            ]
        else:
            outputs = [x for x in body["input"] if x.get("type") == "function_call_output"]
            assert len(outputs) == 1
            observation = json.loads(outputs[0]["output"])
            assert observation["datasetId"] and observation["evidenceIds"] == ["E1", "E2"]
            assert any(x.get("type") == "function_call" and x["call_id"] == outputs[0]["call_id"]
                       for x in body["input"])
            text = forecast_answer("收盘118元 [E1]。")
            item = {"id": "msg_final", "type": "message", "role": "assistant",
                    "status": "completed", "content": [
                        {"type": "output_text", "text": text, "annotations": []}]}
            events = [
                {"type": "response.created", "response": response([])},
                {"type": "response.output_item.added", "output_index": 0,
                 "item": {**item, "content": [], "status": "in_progress"}},
                {"type": "response.content_part.added", "output_index": 0,
                 "content_index": 0, "item_id": "msg_final",
                 "part": {"type": "output_text", "text": "", "annotations": []}},
                {"type": "response.output_text.delta", "output_index": 0,
                 "content_index": 0, "item_id": "msg_final", "delta": text},
                {"type": "response.output_item.done", "output_index": 0, "item": item},
                {"type": "response.completed", "response": response([item])},
            ]
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
            text="".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events))

    cfg = LLMConfig("https://example.com/v1", "sk-react-wire-test", "test-model", "", "user")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        model = build_chat_model(cfg, cfg.model_main, resolve=_resolver("93.184.216.34"))
        model.root_async_client = AsyncOpenAI(api_key=cfg.api_key, base_url=cfg.base_url,
                                              http_client=cast(Any, client), max_retries=0)
        result = await build_graph(MemorySaver()).ainvoke(
            {"question": "分析价格", "symbols": ["600519.SH"]},
            {"configurable": {"thread_id": "real-wire"}},
            context=RunContext(model, FakeIngest(bars_result=_bars(118)), "wire", today=TODAY),
        )
        assert result["tool_calls"] == 1 and result["model_calls"] == 2
        assert result["validation"]["passed"]
        assert result["final"] == forecast_answer("收盘118元 [E1]。")
