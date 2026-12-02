"""Technical research subgraph exposed as one ReAct tool.

Full bars and chart geometry live in invocation context, never in a checkpoint.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from agent.graph.runtime import RunContext
from agent.tools.chart_analysis import build_artifact
from agent.tools.registry import TechnicalArgs


class TechnicalState(TypedDict, total=False):
    result: dict[str, Any]


@dataclass
class TechnicalContext:
    run: RunContext
    request: TechnicalArgs
    call_id: str
    writer: Callable[[Any], None]
    artifact: dict[str, Any] = field(default_factory=dict)


def step(ctx: TechnicalContext, node: str, status: str, message: str, **extra: Any) -> None:
    import time

    ctx.writer({"type": "trace", "id": f"{ctx.call_id}:{node}",
                "callId": f"{ctx.call_id}:{node}", "time": int(time.time() * 1000),
                "title": {"load": "读取研究数据集", "calculate": "计算指标与检验论点",
                          "chart": "生成分析图", "receipt": "等待图表回执"}[node],
                "status": status, "message": message, "parentId": ctx.call_id,
                "node": f"technical.{node}", "kind": "node", "tool": "analyze_technical",
                **extra})


async def load(state: TechnicalState, runtime: Runtime[TechnicalContext]) -> dict[str, Any]:
    ctx = runtime.context
    step(ctx, "load", "running", "检查日线版本与复权口径")
    bars = ctx.run.datasets.get(ctx.request.datasetId)
    if not bars:
        step(ctx, "load", "failed", "数据集不存在，请先获取日线")
        raise ValueError("数据集不存在，请先调用 get_bars")
    step(
        ctx,
        "load",
        "completed",
        f"已读取 {len(bars)} 根日线",
        result={
            "datasetId": ctx.request.datasetId,
            "count": len(bars),
            "asOf": bars[-1].trade_date.isoformat(),
            "adjust": "qfq" if bars[-1].adjusted else "none",
        },
    )
    return {}


async def calculate(state: TechnicalState, runtime: Runtime[TechnicalContext]) -> dict[str, Any]:
    ctx = runtime.context
    step(ctx, "calculate", "running", ctx.request.reason)
    # The bounded CPU calculation runs off the event loop. Geometry stays in context.
    try:
        ctx.artifact = await asyncio.to_thread(
            build_artifact,
            ctx.run.datasets[ctx.request.datasetId],
            ctx.request,
            f"chart-{ctx.run.request_id}-{ctx.call_id}",
        )
    except Exception:
        step(ctx, "calculate", "failed", "指标计算未完成，请检查样本与参数")
        raise
    step(
        ctx,
        "calculate",
        "completed",
        "；".join(ctx.artifact["observations"]),
        result={"observations": ctx.artifact["observations"], "missing": ctx.artifact["missing"]},
    )
    return {}


async def chart(state: TechnicalState, runtime: Runtime[TechnicalContext]) -> dict[str, Any]:
    ctx = runtime.context
    step(ctx, "chart", "running", "正在下发指标与绘图")
    ctx.writer({"type": "chart", **ctx.artifact})
    step(ctx, "chart", "completed", "已下发分析图", result={"chartId": ctx.artifact["id"]})
    return {}


async def receipt(state: TechnicalState, runtime: Runtime[TechnicalContext]) -> dict[str, Any]:
    ctx = runtime.context
    step(ctx, "receipt", "running", "等待浏览器报告绘图状态")
    status = (
        "后台计算完成，图表待用户打开报告后渲染"
        if ctx.run.execution_mode == "background" else "已计算，未启用浏览器图表回执"
    )
    if ctx.run.chart_feedback is not None:
        try:
            status = await asyncio.wait_for(
                ctx.run.chart_feedback(ctx.artifact["id"]), min(6, ctx.run.remaining())
            )
        except TimeoutError:
            status = "浏览器回执超时，仅使用计算结果"
    success = ctx.run.execution_mode == "background" or "已应用" in status or "已渲染" in status
    step(
        ctx,
        "receipt",
        "completed" if success else "failed",
        status,
        result={"chartId": ctx.artifact["id"], "renderStatus": status},
    )
    artifact, request = ctx.artifact, ctx.request
    return {
        "result": {
            "chartId": artifact["id"],
            "renderStatus": status,
            "missing": artifact["missing"],
            "observations": artifact["observations"],
            "evidence": [
                {
                    "kind": "technical",
                    "symbol": request.symbol,
                    "text": (
                        f"分析图 {artifact['id']}，{request.symbol} 日线，"
                        f"{'前复权' if artifact['adjust'] == 'qfq' else '不复权'}，"
                        f"截至 {artifact['bars'][-1]['date']}。情景：{request.scenario}；"
                        f"待检验论点：{request.thesis}；选用原因：{request.reason}。"
                        + "；".join(artifact["observations"])
                        + f"。绘图状态：{status}。"
                    ),
                    "source": f"技术工具 / {artifact['id']}",
                    "numbers": artifact["numbers"],
                    "published": artifact["bars"][-1]["date"],
                    "url": None,
                }
            ],
        }
    }


def build_technical_graph() -> Any:
    graph = StateGraph(TechnicalState, context_schema=TechnicalContext)
    for name, node in [
        ("load", load),
        ("calculate", calculate),
        ("chart", chart),
        ("receipt", receipt),
    ]:
        graph.add_node(name, node)
    graph.add_edge(START, "load")
    graph.add_edge("load", "calculate")
    graph.add_edge("calculate", "chart")
    graph.add_edge("chart", "receipt")
    graph.add_edge("receipt", END)
    return graph.compile(checkpointer=False, name="technical_research")


async def analyze(context: RunContext, request: TechnicalArgs, call_id: str) -> dict[str, Any]:
    result = await build_technical_graph().ainvoke(
        {}, context=TechnicalContext(context, request, call_id, get_stream_writer())
    )
    return dict(result["result"])
