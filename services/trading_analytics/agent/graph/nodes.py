"""ReAct parent graph. Complex capabilities are tool-invoked subgraphs."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import date
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.runtime import Runtime

from agent.graph import rules
from agent.graph.events import emit, trace
from agent.graph.forecast import ensure_forecast, forecast_problems, incomplete_response
from agent.graph.prompts import REACT_PROMPT
from agent.graph.prompts import SYSTEM_PROMPT as SYSTEM_PROMPT
from agent.graph.runtime import RunContext
from agent.tools.executor import execute_tool, public, safe_call_id
from agent.tools.registry import TOOLS


def message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            str(block.get("text", ""))
            for block in content
            if isinstance(block, dict) and block.get("type") in {"text", "output_text"}
        )
    return ""


def assessment_numbers(item: dict[str, Any]) -> dict[str, float]:
    values: dict[str, float] = {}
    for key in ("left", "right", "previousLeft", "previousRight", "score"):
        if item.get(key) is not None:
            values[key] = float(item[key])
    for index, child in enumerate(item.get("children", [])):
        values.update({f"{index}.{key}": value for key, value in assessment_numbers(child).items()})
    return values


class AgentState(TypedDict, total=False):
    question: str
    symbols: list[str]
    messages: Annotated[list[BaseMessage], add_messages]
    evidence: list[dict[str, Any]]
    observations: list[dict[str, Any]]
    coverage: dict[str, dict[str, Any]]
    pending_calls: list[dict[str, Any]]
    model_calls: int
    tool_calls: int
    rounds: int
    draft: str
    final: str
    problems: list[str]
    notes: list[str]
    chart_ids: list[str]
    confidence: str
    validation: dict[str, Any]
    usage: dict[str, int]
    generation_issue: str


async def prepare(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    trace(
        "prepare",
        "准备研究上下文",
        "running",
        "读取本人会话与研究范围",
        kind="node",
        node="prepare",
    )
    ctx.explicit_symbols = bool(state.get("symbols"))
    ctx.allowed_symbols.update(state.get("symbols", []))
    if not ctx.explicit_symbols and ctx.history:
        ctx.allow_symbols(ctx.history[-1].get("symbols", []))
    messages: list[BaseMessage] = []
    for item in ctx.history:
        content = ctx.clean(str(item["content"])).replace("[E", "[历史证据E")
        cls = HumanMessage if item["role"] == "user" else AIMessage
        messages.append(cls(content=content))
    messages.append(HumanMessage(content=ctx.clean(state["question"])))
    trace(
        "prepare",
        "准备研究上下文",
        "completed",
        "研究上下文已就绪",
        kind="node",
        node="prepare",
        result={"historyMessages": len(messages) - 1, "symbols": sorted(ctx.allowed_symbols)},
    )
    initial_evidence: list[dict[str, Any]] = []
    if ctx.strategy_assessment:
        for item in ctx.strategy_assessment.get("items", []):
            if item.get("dataDate") and not item.get("missing"):
                initial_evidence.append(
                    {
                        "id": f"E{len(initial_evidence) + 1}",
                        "kind": "technical",
                        "symbol": item["symbol"],
                        "source": "ingest日线 / 策略规则计算",
                        "text": json.dumps(item, ensure_ascii=False),
                        "published": item["dataDate"],
                        "numbers": assessment_numbers(item),
                        "url": None,
                    }
                )
    return {
        "messages": messages,
        "evidence": initial_evidence,
        "coverage": {},
        "notes": [],
        "chart_ids": [],
        "model_calls": 0,
        "tool_calls": 0,
        "rounds": 0,
        "problems": [],
    }


def model_input(state: AgentState, ctx: RunContext, closing: bool) -> list[BaseMessage]:
    context = {
        "today": str(ctx.today or rules.today_shanghai()),
        "symbols": sorted(ctx.allowed_symbols),
        "evidence": state.get("evidence", []),
        "missing": state.get("notes", []),
        "remainingToolCalls": max(0, ctx.max_tool_calls - state.get("tool_calls", 0)),
        "strategyAssessment": ctx.strategy_assessment,
    }
    content = REACT_PROMPT + "\n本轮可信上下文：\n" + json.dumps(context, ensure_ascii=False)
    if ctx.strategy_assessment is not None:
        content += (
            "\n策略条件由程序计算，必须按strategyAssessment原样解释，不得覆盖条件状态。"
            "后台图表只代表已计算，不能宣称浏览器已绘制。"
            "如rankingScope=covered，排名只适用于已覆盖标的，必须说明覆盖数，不能称为全市场最强。"
            "筛选分数使用assessment.adjust口径；后续技术工具如用不同复权口径，必须分别说明。"
        )
    if closing:
        content += "\n研究预算已用尽，不得调用工具。根据已有证据给出答案或说明数据缺失。"
        content += "必须优先完成最后的未来1—5个交易日趋势预测总结，不能停在中间数据章节。"
    return [SystemMessage(content=content), *state.get("messages", [])]


async def agent(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    turn = state.get("model_calls", 0) + 1
    step_id = f"agent-{turn}"
    closing = (
        turn >= ctx.max_model_calls
        or state.get("tool_calls", 0) >= ctx.max_tool_calls
        or ctx.remaining() <= 30
    )
    title = "整理研究结论" if closing else "研究决策"
    trace(
        step_id,
        title,
        "running",
        "基于已有证据收尾" if closing else "选择工具或生成分析结论",
        kind="node",
        node="agent",
    )
    prompt = model_input(state, ctx, closing)
    if len(repr(prompt)) > ctx.max_input_chars or ctx.remaining() < 1 or turn > ctx.max_model_calls:
        trace(step_id, title, "failed", "上下文或运行时间达到上限", kind="node", node="agent")
        return {
            "model_calls": ctx.max_model_calls,
            "draft": "研究达到运行限制，请缩小问题范围后重试。",
            "rounds": state.get("rounds", 0) + 1,
            "pending_calls": [],
            "notes": [*state.get("notes", []), "上下文或运行时间达到上限"],
        }
    try:
        model = (
            ctx.llm if closing else ctx.llm.bind_tools([tool.schema() for tool in TOOLS.values()])
        )
    except (AttributeError, NotImplementedError) as exc:
        trace(step_id, title, "failed", "模型不支持函数工具调用", kind="node", node="agent")
        raise ValueError("当前模型不支持 function calling（函数工具调用），无法运行 ReAct") from exc
    emit("draft_reset", round=state.get("rounds", 0) + 1)
    combined: Any = None
    pending = ""
    # Keep a tail so a credential split across adjacent deltas is redacted as one string.
    emitted_chars = 0
    visible = ""
    last_flush = time.monotonic()
    try:
        async with asyncio.timeout(min(60, ctx.remaining())):
            async for chunk in model.astream(prompt):
                combined = chunk if combined is None else combined + chunk
                visible += message_text(chunk.content)
                safe = ctx.clean(visible)
                safe_end = max(emitted_chars, len(safe) - ctx.redaction_tail)
                pending = safe[emitted_chars:safe_end]
                if pending and (len(pending) >= 160 or time.monotonic() - last_flush >= 0.06):
                    emit("token", text=pending)
                    emitted_chars = safe_end
                    last_flush = time.monotonic()
    except Exception:
        trace(step_id, title, "failed", "模型请求未完成", kind="node", node="agent")
        raise
    tail = ctx.clean(visible)[emitted_chars:]
    if tail:
        emit("token", text=tail)
    if combined is None:
        raise ValueError("模型返回空响应")
    text = ctx.clean(message_text(combined.content))
    calls = public(getattr(combined, "tool_calls", []), ctx)
    if getattr(combined, "invalid_tool_calls", []):
        trace(step_id, title, "failed", "模型返回无效工具参数", kind="node", node="agent")
        return {
            "messages": [HumanMessage(content="工具调用参数不是合法JSON，请按schema重试。")],
            "model_calls": turn,
            "pending_calls": [],
            "draft": "",
            "problems": [],
        }
    normalized = [
        {"name": call["name"], "args": call["args"], "id": safe_call_id(ctx.request_id, turn, i)}
        for i, call in enumerate(calls)
    ]
    # Never checkpoint the provider's raw response or reasoning blocks.
    reply = AIMessage(content=text, tool_calls=normalized)
    if calls:
        emit("draft_reset", round=state.get("rounds", 0) + 1)
        trace(
            step_id,
            title,
            "completed",
            "已选择研究工具",
            kind="node",
            node="agent",
            result={"tools": [c["name"] for c in normalized], "summary": text},
        )
    else:
        trace(
            step_id,
            title,
            "completed",
            "候选答案已生成",
            kind="node",
            node="agent",
            result={"answer": text},
        )
    return {
        "messages": [reply],
        "model_calls": turn,
        "pending_calls": normalized,
        "draft": "" if calls else text,
        "rounds": state.get("rounds", 0) + (0 if calls else 1),
        "generation_issue": (
            "模型输出达到长度上限，需精简正文并完整给出最后的预测总结"
            if incomplete_response(getattr(combined, "response_metadata", {}))
            else ""
        ),
    }


async def tools(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    calls = state.get("pending_calls", [])
    parent = f"agent-{state['model_calls']}"
    step_id = f"tools-{state['model_calls']}"
    trace(
        step_id,
        "执行研究工具",
        "running",
        f"执行 {len(calls)} 个工具调用",
        kind="node",
        node="tools",
        parentId=parent,
    )
    gate = asyncio.Semaphore(3)
    used = state.get("tool_calls", 0)

    async def one(index: int, call: dict[str, Any]) -> dict[str, Any]:
        async with gate:
            result = await execute_tool(call, ctx, parent, used + index < ctx.max_tool_calls)
            name = result["tool"]
            trace(
                result["callId"],
                TOOLS[name].title if name in TOOLS else "未知工具",
                "completed" if result["status"] in {"ok", "partial"} else "failed",
                "；".join(result.get("missing", [])) or "工具执行完成，正在登记证据",
                kind="tool",
                node="tools",
                tool=name,
                result=result,
                parentId=parent,
            )
            return result

    results = await asyncio.gather(*(one(i, call) for i, call in enumerate(calls)))
    trace(
        step_id,
        "执行研究工具",
        "completed",
        "工具结果已返回",
        kind="node",
        node="tools",
        parentId=parent,
        result={"statuses": [r["status"] for r in results]},
    )
    return {"observations": results, "tool_calls": used + len(calls)}


async def observe(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    evidence = list(state.get("evidence", []))
    notes = list(state.get("notes", []))
    charts = list(state.get("chart_ids", []))
    coverage = {key: dict(value) for key, value in state.get("coverage", {}).items()}
    messages: list[BaseMessage] = []
    step_id = f"observe-{state['model_calls']}"
    trace(step_id, "整理工具观察", "running", "登记证据与数据缺口", kind="node", node="observe")
    for result in state.get("observations", []):
        ids: list[str] = []
        for item in result.get("evidence", []):
            existing = next(
                (
                    e
                    for e in evidence
                    if {k: v for k, v in e.items() if k != "id"}
                    == {k: v for k, v in item.items() if k != "id"}
                ),
                None,
            )
            if existing is None:
                existing = {**item, "id": f"E{len(evidence) + 1}"}
                evidence.append(existing)
            ids.append(existing["id"])
        notes.extend(n for n in result.get("missing", []) if n not in notes)
        ctx.allow_symbols(result.get("discovered", []))
        if result.get("chartId") and result["chartId"] not in charts:
            charts.append(result["chartId"])
        if result.get("symbol") and result.get("latestBar"):
            coverage.setdefault(result["symbol"], {})["latest_bar"] = result["latestBar"]
        output = {k: v for k, v in result.items() if k not in {"evidence", "discovered"}}
        output["evidenceIds"] = ids
        output["evidence"] = [e for e in evidence if e["id"] in ids]
        messages.append(
            ToolMessage(
                content=json.dumps(output, ensure_ascii=False), tool_call_id=result["callId"]
            )
        )
        name = result["tool"]
        trace(
            result["callId"],
            TOOLS[name].title if name in TOOLS else "未知工具",
            "completed" if result["status"] in {"ok", "partial"} else "failed",
            "；".join(result.get("missing", [])) or f"已取得 {len(ids)} 条证据",
            kind="tool",
            node="tools",
            tool=name,
            result=output,
            parentId=f"agent-{state['model_calls']}",
        )
    trace(
        step_id,
        "整理工具观察",
        "completed",
        f"累计 {len(evidence)} 条证据",
        kind="node",
        node="observe",
        result={"evidenceIds": [e["id"] for e in evidence], "missing": notes},
    )
    return {
        "messages": messages,
        "evidence": evidence,
        "notes": notes,
        "chart_ids": charts,
        "coverage": coverage,
        "symbols": sorted(ctx.allowed_symbols),
        "pending_calls": [],
        "observations": [],
    }


def state_evidence(state: AgentState) -> list[rules.Evidence]:
    return [
        rules.Evidence(
            id=e["id"],
            kind=e["kind"],
            text=e["text"],
            source=e["source"],
            published=date.fromisoformat(e["published"]) if e.get("published") else None,
            numbers=e.get("numbers", {}),
            url=e.get("url"),
        )
        for e in state.get("evidence", [])
    ]


async def validate(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    step_id = f"validate-{state.get('rounds', 0)}"
    trace(
        step_id,
        "校验证据与数字",
        "running",
        "检查引用、数字与新闻时效",
        kind="node",
        node="validate",
    )
    verdict = rules.critique(
        state.get("draft", ""), state_evidence(state), ctx.today or rules.today_shanghai()
    )
    problems = [
        *verdict.problems,
        *forecast_problems(
            state.get("draft", ""),
            state.get("evidence", []),
            sorted(ctx.allowed_symbols),
            ctx.today or rules.today_shanghai(),
        ),
    ]
    if state.get("generation_issue"):
        problems.append(state["generation_issue"])
    if not state.get("draft", "").strip():
        problems = [*problems, "模型没有返回可见答案"]
    trace(
        step_id,
        "校验证据与数字",
        "failed" if problems else "completed",
        f"发现 {len(problems)} 项需核对" if problems else "引用与数字校验通过",
        kind="node",
        node="validate",
        result={"problems": problems},
    )
    messages: list[BaseMessage] = []
    if problems:
        messages.append(
            HumanMessage(content="校验发现问题，请补查或修正答案：\n" + "\n".join(problems))
        )
    return {
        "problems": problems,
        "messages": messages,
        "validation": {"passed": not problems, "problems": problems},
    }


async def finalize(state: AgentState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    trace(
        "finalize", "汇总分析结果", "running", "汇总答案、来源与限制", kind="node", node="finalize"
    )
    today = ctx.today or rules.today_shanghai()
    confidences: dict[str, str] = {}
    for symbol in sorted(ctx.allowed_symbols):
        items = [e for e in state.get("evidence", []) if e.get("symbol") == symbol]
        latest = state.get("coverage", {}).get(symbol, {}).get("latest_bar")
        subset: AgentState = {"evidence": items}
        confidences[symbol] = rules.assess_confidence(
            state_evidence(subset),
            rules.DataAvailability(
                price_ok=bool(latest),
                news_ok=any(e["kind"] == "news" for e in items),
                hot_ok=False,
                latest_bar=date.fromisoformat(latest) if latest else None,
            ),
            today,
        )
    rank = {"low": 0, "medium": 1, "high": 2}
    confidence = min(confidences.values(), key=rank.__getitem__) if confidences else "low"
    body = state.get("draft", "").strip() or "证据不足，未能完成本次研究，请缩小范围后重试。"
    body, forecast_fallback = ensure_forecast(
        body, state.get("evidence", []), sorted(ctx.allowed_symbols), today
    )
    if state.get("problems"):
        body = (
            "注意：以下结论未通过证据校验，仅供参考。\n"
            + "\n".join(f"- {p}" for p in state["problems"])
            + "\n\n"
            + body
        )
    trace(
        "finalize",
        "汇总分析结果",
        "completed",
        "分析结果已汇总",
        kind="node",
        node="finalize",
        result={
            "confidence": confidence,
            "bySymbol": confidences,
            "validation": state.get("validation", {}),
        },
    )
    return {
        "final": body,
        "confidence": confidence,
        "validation": {
            **state.get("validation", {}),
            "confidenceBySymbol": confidences,
            "forecastFallback": forecast_fallback,
        },
        "usage": {
            "modelCalls": state.get("model_calls", 0),
            "toolCalls": state.get("tool_calls", 0),
        },
    }


def after_agent(state: AgentState) -> Literal["tools", "validate", "agent"]:
    if state.get("pending_calls"):
        return "tools"
    if not state.get("draft") and state.get("model_calls", 0) < 8:
        return "agent"
    return "validate"


def after_validate(state: AgentState, runtime: Runtime[RunContext]) -> Literal["agent", "finalize"]:
    if (
        state.get("problems")
        and state.get("rounds", 0) < 2
        and state.get("model_calls", 0) < runtime.context.max_model_calls
        and runtime.context.remaining() > 1
    ):
        return "agent"
    return "finalize"


def build_graph(checkpointer: Any) -> Any:
    graph = StateGraph(AgentState, context_schema=RunContext)
    for name, node in [
        ("prepare", prepare),
        ("agent", agent),
        ("tools", tools),
        ("observe", observe),
        ("validate", validate),
        ("finalize", finalize),
    ]:
        graph.add_node(name, node)
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "agent")
    graph.add_conditional_edges("agent", after_agent)
    graph.add_edge("tools", "observe")
    graph.add_edge("observe", "agent")
    graph.add_conditional_edges("validate", after_validate)
    graph.add_edge("finalize", END)
    return graph.compile(checkpointer=checkpointer, name="research_react")
