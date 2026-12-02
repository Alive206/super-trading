"""Deterministic evaluation followed by the existing research runner."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from psycopg.types.json import Jsonb

from agent.services.runner import RunDeps, execute
from agent.store import runs
from agent.store import strategies as store
from agent.strategies.rules import SHANGHAI, SYMBOL, Definition, evaluate


class ExecutionState(TypedDict, total=False):
    assessment: dict[str, Any]


@dataclass
class ExecutionContext:
    deps: RunDeps
    execution: dict[str, Any]
    definition: Definition
    deadline: float = field(default_factory=lambda: time.monotonic() + 180)


async def assess(state: ExecutionState, runtime: Runtime[ExecutionContext]) -> dict[str, Any]:
    ctx, execution = runtime.context, runtime.context.execution
    deps, definition = ctx.deps, ctx.definition
    scheduled = datetime.fromtimestamp(execution["scheduled_for"] / 1000, UTC).astimezone(SHANGHAI)
    calendar = await asyncio.wait_for(
        deps.ingest.calendar(scheduled.date().isoformat(), str(execution["id"])), 6
    )
    if calendar["state"] == "unknown":
        return {"assessment": {"stop": "blocked", "summary": "交易日历未知，未执行分析"}}
    if execution["settings"]["trading_days_only"] and calendar["state"] == "closed":
        return {"assessment": {"stop": "skipped", "summary": "休市日，已跳过分析"}}
    expected = calendar.get("latestTradingDate")
    if calendar["state"] == "open":
        expected = scheduled.date().isoformat()
    if not expected:
        return {"assessment": {"stop": "blocked", "summary": "交易日期缺失，未执行分析"}}
    frozen = (execution.get("result") or {}).get("symbols")
    symbols = frozen or definition.universe.symbols
    if definition.universe.type == "watchlist" and not frozen:
        symbols = await asyncio.wait_for(
            deps.user.watchlist(execution["user_id"], str(execution["id"])), 6
        )
    if not symbols or len(symbols) > 5 or any(not SYMBOL.fullmatch(s) for s in symbols):
        return {
            "assessment": {"stop": "blocked", "summary": "策略标的须为1至5个，请调整自选股范围"}
        }
    await store.one(
        deps.pool,
        "UPDATE trade_agent_strategy_execution SET result=%s WHERE id=%s RETURNING id",
        (Jsonb({"symbols": symbols}), execution["id"]),
    )
    entries = []
    for symbol in symbols:
        try:
            bars = await asyncio.wait_for(deps.ingest.bars(symbol, 130, str(execution["id"])), 6)
            valid = bool(
                bars
                and expected
                and bars[-1].trade_date.isoformat() == expected
                and all(b.adjusted for b in bars)
            )
            evaluation = evaluate(definition.condition, bars if valid else [])
            entries.append(
                {
                    "symbol": symbol,
                    **evaluation,
                    "dataDate": bars[-1].trade_date.isoformat() if bars else None,
                    "missing": [] if valid else ["日线日期或复权口径不符合策略要求"],
                }
            )
        except Exception:
            entries.append(
                {
                    "symbol": symbol,
                    "rule": "策略条件",
                    "value": None,
                    "missing": ["日线数据暂不可用"],
                }
            )
    values = [item["value"] for item in entries]
    outcome = (
        "triggered"
        if True in values
        else "insufficient_data"
        if None in values
        else "not_triggered"
    )
    summary = {
        "triggered": "条件满足",
        "insufficient_data": "数据不足",
        "not_triggered": "条件未满足",
    }[outcome]
    assessment = {
        "outcome": outcome,
        "summary": summary,
        "items": entries,
        "dataDate": expected,
        "symbols": symbols,
        "adjust": "qfq",
    }
    stale = any(item.get("missing") for item in entries)
    if stale and execution["slot"].startswith("daily:"):
        now = datetime.now(UTC)
        if (now - scheduled).total_seconds() < 1800:
            assessment["defer"] = True
            assessment["retryAfter"] = int(now.timestamp() * 1000) + 60000
    await store.one(
        deps.pool,
        "UPDATE trade_agent_strategy_execution SET result=%s WHERE id=%s RETURNING id",
        (Jsonb(assessment), execution["id"]),
    )
    return {"assessment": assessment}


async def research(state: ExecutionState, runtime: Runtime[ExecutionContext]) -> dict[str, Any]:
    ctx = runtime.context
    assessment = state["assessment"]
    if assessment.get("stop") or assessment.get("defer"):
        return {}
    question = (
        "请解释本次策略的确定性计算结果，引用实际数据日期，补充必要研究并说明缺失。策略原文："
    )
    question += str(ctx.definition.name)
    question += "\n规则评估（不能更改）：" + json.dumps(assessment, ensure_ascii=False)
    run = await store.execution_run(ctx.deps.pool, ctx.execution, assessment["symbols"], question)
    await execute(ctx.deps, run, assessment=assessment, deadline=ctx.deadline)
    final = await runs.get_run(ctx.deps.pool, run.user_id, run.id)
    assert final
    research_result = final.result or {}
    validation = research_result.get("validation", {})
    research_status = (
        "failed"
        if final.status != "succeeded"
        else "limited"
        if validation.get("passed") is False
        else "complete"
    )
    return {
        "assessment": {
            **assessment,
            "runId": run.id,
            "researchStatus": research_status,
            "answer": (final.result or {}).get("answer", ""),
            "researchError": final.error,
        }
    }


def build_execution_graph() -> Any:
    graph = StateGraph(ExecutionState, context_schema=ExecutionContext)
    graph.add_node("evaluate_rules", assess)
    graph.add_node("research", research)
    graph.add_edge(START, "evaluate_rules")
    graph.add_edge("evaluate_rules", "research")
    graph.add_edge("research", END)
    return graph.compile(checkpointer=False)
