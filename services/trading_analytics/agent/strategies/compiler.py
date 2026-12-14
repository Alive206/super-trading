"""A bounded compiler graph; it cannot enable schedules or send notifications."""

from __future__ import annotations

import asyncio
import json
from typing import Any, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from agent.graph.events import trace
from agent.graph.nodes import message_text
from agent.graph.runtime import RunContext
from agent.strategies.defaults import trend_preset
from shared.strategy_rules import Definition, describe_definition
from shared.timeouts import MARKET_QUERY_SECONDS


class CompileState(TypedDict, total=False):
    prompt: str
    candidates: list[dict[str, Any]]
    result: dict[str, Any]
    queries: list[str]


async def parse_intent(state: CompileState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    trace("parse_intent", "解析策略意图", "running", "提取标的与分析条件", node="parse_intent")
    preset = trend_preset(state["prompt"])
    if preset:
        trace(
            "parse_intent", "生成趋势方案", "completed", "采用可调整的默认参数", node="parse_intent"
        )
        return {
            "result": {
                "status": "ready",
                "definition": preset.model_dump(),
                "explanation": describe_definition(preset),
                "assumptions": preset.assumptions,
                "questions": [],
            }
        }
    reply = await ctx.llm.ainvoke(
        [
            SystemMessage(
                content="从策略描述提取最多5个股票名称或股票代码，仅输出JSON："
                '{"queries":["贵州茅台"]}。自选股策略或没有明确股票时输出空数组。'
            ),
            HumanMessage(content=ctx.clean(state["prompt"])),
        ]
    )
    try:
        raw = json.loads(ctx.clean(message_text(reply.content)))
        queries = raw.get("queries", [])
        if not isinstance(queries, list):
            raise ValueError("invalid queries")
        trace("parse_intent", "解析策略意图", "completed", "已提取标的查询", node="parse_intent")
        return {"queries": [str(q)[:32] for q in queries[:5]]}
    except (ValueError, TypeError, AttributeError):
        return {"queries": []}


async def resolve(state: CompileState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    trace(
        "resolve_symbols", "确认策略标的", "running", "搜索股票名称与代码", node="resolve_symbols"
    )
    candidates: list[dict[str, Any]] = []
    for query in state.get("queries", []):
        try:
            results = await asyncio.wait_for(
                runtime.context.ingest.search(query, runtime.context.request_id),
                MARKET_QUERY_SECONDS,
            )
            candidates.extend(results[:10])
        except Exception:
            continue
    trace(
        "resolve_symbols",
        "确认策略标的",
        "completed",
        f"找到{len(candidates)}项候选",
        node="resolve_symbols",
    )
    return {"candidates": candidates}


async def compile_definition(state: CompileState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    schema = Definition.model_json_schema()
    instruction = (
        "将用户原文编译成只读分析策略。支持A股日线、前复权或不复权、SMA均线、量价比较、"
        "cross_above/cross_below、and/or、mul。无下单能力。输出一个JSON对象："
        '{"definition":符合schema的对象或null,"questions":[需澄清的问题]}。'
        "只描述目标时主动使用可执行默认值，并在definition.assumptions逐项说明，可供用户调整。"
        "默认近一个月=20交易日；上涨趋势=收盘价>MA20且MA5>MA20；"
        "放量=当前成交量>前5日均量的1.5倍；最强=selection按窗口涨幅降序取前5只。"
        "全市场/整个市场用universe.type=market、symbols为空，不要求用户填代码；"
        "全市场默认adjust=raw不复权并在assumptions中说明口径和实际数据覆盖限制。"
        "只对不支持的精确指标、股票名称歧义或矛盾条件澄清，最多一个简短问题。"
        "名称对应代码必须来自候选列表；用户明确给出的合法完整股票代码可以使用。"
        "未指定范围时默认本人自选股并说明。自选股用universe.type=watchlist。"
        "不能用自选股替代明确的全市场要求。最多5只是筛选结果数量，不限制市场扫描范围。"
        "不要向用户输出schema、universe、候选代码等实现细节。"
        "先前N日均量必须lag=1。所有小数常数使用字符串。不要输出markdown。\nSchema:"
        + json.dumps(schema, ensure_ascii=False)
        + "\n搜索候选:"
        + json.dumps(state.get("candidates", []), ensure_ascii=False)
    )
    errors = ""
    for _ in range(3):
        trace(
            "compile_validate",
            "生成并校验规则",
            "running",
            "校验支持能力与参数",
            node="compile_validate",
        )
        response = await ctx.llm.ainvoke(
            [
                SystemMessage(content=instruction),
                HumanMessage(content=ctx.clean(state["prompt"]) + errors),
            ]
        )
        try:
            raw = json.loads(ctx.clean(message_text(response.content)))
            if raw.get("questions"):
                trace(
                    "compile_validate",
                    "生成并校验规则",
                    "completed",
                    "需要补充策略条件",
                    node="compile_validate",
                )
                return {
                    "result": {
                        "status": "clarification",
                        "questions": [str(q)[:160] for q in raw["questions"][:1]],
                    }
                }
            definition = Definition.model_validate(raw["definition"])
            candidates = {c["symbol"] for c in state.get("candidates", [])}
            if any(
                s not in candidates and s not in state["prompt"]
                for s in definition.universe.symbols
            ):
                raise ValueError("标的代码未得到搜索结果或用户原文确认")
            trace(
                "compile_validate",
                "生成并校验规则",
                "completed",
                "策略规则校验通过",
                node="compile_validate",
            )
            return {
                "result": {
                    "status": "ready",
                    "definition": definition.model_dump(),
                    "explanation": describe_definition(definition),
                    "assumptions": definition.assumptions,
                    "questions": [],
                }
            }
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            errors = "\n请修正结构和范围错误：" + ctx.clean(str(exc))[:1200]
    return {
        "result": {"status": "failed", "questions": ["策略无法通过校验，请明确标的、周期和条件"]}
    }


def build_compiler() -> Any:
    graph = StateGraph(CompileState, context_schema=RunContext)
    graph.add_node("parse_intent", parse_intent)
    graph.add_node("resolve_symbols", resolve)
    graph.add_node("compile_validate", compile_definition)
    graph.add_edge(START, "parse_intent")
    graph.add_conditional_edges(
        "parse_intent", lambda state: END if state.get("result") else "resolve_symbols"
    )
    graph.add_edge("resolve_symbols", "compile_validate")
    graph.add_edge("compile_validate", END)
    return graph.compile(checkpointer=False)
