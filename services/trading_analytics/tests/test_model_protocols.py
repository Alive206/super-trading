"""Native provider serialization, tool results and visible streaming text, without network."""

from __future__ import annotations

import json
from typing import Any, cast

import httpx
import pytest
from langchain_core.messages import HumanMessage, ToolMessage

from agent.clients.catalog import models_url, parse_catalog
from agent.clients.llm import build_chat_model
from agent.clients.user import LLMConfig
from agent.graph.nodes import message_text
from tests.test_llm_safety import _resolver

TOOL = {
    "type": "function",
    "function": {
        "name": "lookup",
        "description": "Lookup a stock",
        "parameters": {
            "type": "object",
            "properties": {"symbol": {"type": "string"}},
            "required": ["symbol"],
        },
    },
}


@pytest.mark.parametrize(
    "protocol",
    [
        "openai-chat-completions",
        "anthropic-messages",
        "gemini-api",
    ],
)
async def test_native_tools_and_streaming(protocol: str) -> None:
    bodies: list[dict[str, Any]] = []
    paths: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        bodies.append(body)
        paths.append(req.url.path)
        first = len(bodies) == 1
        if protocol == "openai-chat-completions":
            assert req.url.path == "/v1/chat/completions"
            assert body["tools"][0]["function"]["name"] == "lookup" if first else True
            if first:
                return httpx.Response(
                    200,
                    json={
                        "id": "chat1",
                        "object": "chat.completion",
                        "model": "test-model",
                        "choices": [
                            {
                                "index": 0,
                                "finish_reason": "tool_calls",
                                "message": {
                                    "role": "assistant",
                                    "content": None,
                                    "tool_calls": [
                                        {
                                            "id": "tool1",
                                            "type": "function",
                                            "function": {
                                                "name": "lookup",
                                                "arguments": '{"symbol":"600519.SH"}',
                                            },
                                        }
                                    ],
                                },
                            }
                        ],
                    },
                )
            assert any(m.get("role") == "tool" for m in body["messages"])
            chunk = {
                "id": "chat2",
                "object": "chat.completion.chunk",
                "model": "test-model",
                "choices": [
                    {
                        "index": 0,
                        "delta": {"role": "assistant", "content": "已分析"},
                        "finish_reason": None,
                    }
                ],
            }
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n",
            )
        if protocol == "anthropic-messages":
            assert req.url.path == "/v1/messages"
            assert req.headers["x-api-key"] == "test-key"
            if first:
                assert body["tools"][0]["name"] == "lookup"
                return httpx.Response(
                    200,
                    json={
                        "id": "msg1",
                        "type": "message",
                        "role": "assistant",
                        "model": "test-model",
                        "content": [
                            {
                                "type": "tool_use",
                                "id": "tool1",
                                "name": "lookup",
                                "input": {"symbol": "600519.SH"},
                            }
                        ],
                        "stop_reason": "tool_use",
                        "usage": {"input_tokens": 1, "output_tokens": 1},
                    },
                )
            assert any(
                block.get("type") == "tool_result"
                for m in body["messages"]
                for block in m.get("content", [])
                if isinstance(block, dict)
            )
            events = [
                (
                    "message_start",
                    {
                        "type": "message_start",
                        "message": {
                            "id": "msg2",
                            "type": "message",
                            "role": "assistant",
                            "model": "test-model",
                            "content": [],
                            "usage": {"input_tokens": 1, "output_tokens": 0},
                        },
                    },
                ),
                (
                    "content_block_start",
                    {
                        "type": "content_block_start",
                        "index": 0,
                        "content_block": {"type": "text", "text": ""},
                    },
                ),
                (
                    "content_block_delta",
                    {
                        "type": "content_block_delta",
                        "index": 0,
                        "delta": {"type": "text_delta", "text": "已分析"},
                    },
                ),
                ("content_block_stop", {"type": "content_block_stop", "index": 0}),
                (
                    "message_delta",
                    {
                        "type": "message_delta",
                        "delta": {"stop_reason": "end_turn"},
                        "usage": {"output_tokens": 1},
                    },
                ),
                ("message_stop", {"type": "message_stop"}),
            ]
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text="".join(f"event: {name}\ndata: {json.dumps(e)}\n\n" for name, e in events),
            )
        assert req.url.path.startswith("/v1beta/models/test-model:")
        assert req.headers["x-goog-api-key"] == "test-key"
        if first:
            assert body["tools"][0]["functionDeclarations"][0]["name"] == "lookup"
            part: dict[str, Any] = {
                "functionCall": {"name": "lookup", "args": {"symbol": "600519.SH"}}
            }
        else:
            assert any("functionResponse" in p for c in body["contents"] for p in c["parts"])
            part = {"text": "已分析"}
        payload = {
            "candidates": [
                {"content": {"role": "model", "parts": [part]}, "finishReason": "STOP", "index": 0}
            ]
        }
        if first:
            return httpx.Response(200, json=payload)
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text=f"data: {json.dumps(payload)}\n\n",
        )

    base = (
        "https://example.com/v1" if protocol == "openai-chat-completions" else "https://example.com"
    )
    config = LLMConfig(
        base_url=base,
        api_key="test-key",
        model_main="test-model",
        model_fast="test-model",
        source="user",
        api_protocol=protocol,
    )
    model = build_chat_model(config, "test-model", resolve=_resolver("93.184.216.34"))
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        if protocol == "openai-chat-completions":
            from openai import AsyncOpenAI

            model.root_async_client = AsyncOpenAI(
                api_key=config.api_key, base_url=base, http_client=cast(Any, client)
            )
            model.async_client = model.root_async_client.chat.completions
        elif protocol == "anthropic-messages":
            model.http_async_client = client
        else:
            from google import genai
            from google.genai.types import HttpOptions

            model.client = genai.Client(
                api_key=config.api_key,
                http_options=HttpOptions(
                    base_url=base,
                    api_version="v1beta",
                    httpx_async_client=client,
                ),
            )
        bound = model.bind_tools([TOOL])
        messages: list[Any] = [HumanMessage(content="分析股票")]
        reply = await bound.ainvoke(messages)
        assert reply.tool_calls[0]["args"] == {"symbol": "600519.SH"}
        messages.extend(
            [reply, ToolMessage(content="完成", tool_call_id=reply.tool_calls[0]["id"])]
        )
        text = "".join([message_text(chunk.content) async for chunk in model.astream(messages)])
        assert text == "已分析"
        assert len(paths) == 2


def test_catalog_paths_and_native_identifiers() -> None:
    assert (
        models_url("https://example.com/v1", "anthropic-messages")
        == "https://example.com/v1/models"
    )
    assert (
        models_url("https://example.com/v1beta", "gemini-api")
        == "https://example.com/v1beta/models"
    )
    assert parse_catalog({"models": [{"name": "models/gemini-test", "displayName": "Gemini"}]}) == [
        {"name": "Gemini", "model": "gemini-test"},
    ]
