"""Scripted native tool responses for ReAct tests; no provider/network calls."""
from collections.abc import AsyncIterator
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk


class ScriptedModel:
    def __init__(self, responses: list[Any], **kwargs: Any):
        self.responses = responses
        self.inputs: list[Any] = []
        self.index = 0
        self._api_key = kwargs.get("api_key", "")

    def bind_tools(self, tools: Any) -> "ScriptedModel":
        return self

    async def astream(self, messages: Any) -> AsyncIterator[AIMessageChunk]:
        self.inputs.append(messages)
        item = self.responses[min(self.index, len(self.responses) - 1)]
        self.index += 1
        if isinstance(item, Exception):
            raise item
        if isinstance(item, str):
            for offset in range(0, len(item), 50):
                yield AIMessageChunk(content=item[offset:offset + 50])
        else:
            yield AIMessageChunk(content=item.content, tool_calls=item.tool_calls)


def call(name: str, **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "native-call"}])


def standard_model(
    responses: list[str], *, technical: bool = False, **kwargs: Any
) -> ScriptedModel:
    from tests.test_chart_analysis import request
    turns: list[Any] = [call("get_bars", symbol="600519.SH"),
                        call("get_stock_news", symbol="600519.SH")]
    if technical:
        # Resolve dataset references from actual tool observations instead of hardcoding hashes.
        class TechnicalModel(ScriptedModel):
            async def astream(self, messages: Any) -> AsyncIterator[AIMessageChunk]:
                import json
                if self.index == 2:
                    datasets = [json.loads(m.content)["datasetId"] for m in messages
                                if getattr(m, "type", "") == "tool" and "datasetId" in m.content]
                    self.responses[2] = call("analyze_technical", datasetId=datasets[-1],
                                             **request().model_dump())
                async for chunk in super().astream(messages):
                    yield chunk
        return TechnicalModel([*turns, call("analyze_technical"), *responses], **kwargs)
    return ScriptedModel([*turns, *responses], **kwargs)
