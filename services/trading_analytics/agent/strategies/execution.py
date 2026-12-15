"""Deterministic evaluation followed by the existing research runner."""

from __future__ import annotations

import asyncio
import json
import logging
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
from agent.strategies.rules import SHANGHAI, SYMBOL, Definition
from shared.strategy_rules import evaluate_definition
from shared.timeouts import MARKET_QUERY_SECONDS

log = logging.getLogger(__name__)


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
        deps.ingest.calendar(scheduled.date().isoformat(), str(execution["id"])),
        min(MARKET_QUERY_SECONDS, max(0, ctx.deadline - time.monotonic() - 30)),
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
    if definition.universe.type == "market":
        frozen_result = execution.get("result") or {}
        if "coverage" in frozen_result and frozen_result.get("rankingScope") == "market":
            return {"assessment": frozen_result}
        assessment = await asyncio.wait_for(
            deps.ingest.screen(definition.model_dump(), expected, str(execution["id"])),
            min(MARKET_QUERY_SECONDS, max(0, ctx.deadline - time.monotonic() - 30)),
        )
        coverage = assessment.get("coverage", {})
        if coverage.get("eligible", 0) < coverage.get("total", 0):
            partial = {**frozen_result, **assessment}
            # Preserve the screen results before asking ingest to schedule the warmup. If the
            # internal job endpoint is briefly unavailable, the strategy should retry with its
            # partial coverage after the normal warmup delay instead of becoming terminally failed.
            await _save_execution_result(deps, execution["id"], partial)
            summary = "全市场行情首次入库中，完成后继续筛选"
            try:
                job = await deps.ingest.ensure_backfill(str(execution["id"]))
                if job.get("dailySyncRunning"):
                    summary = "行情日更正在运行，完成后继续全市场筛选"
                elif not job.get("running") and not job.get("started"):
                    summary = "行情回填未能启动，将稍后重试"
            except Exception as exc:
                log.warning(
                    "market strategy %s could not start ingest backfill: %s",
                    execution["id"],
                    type(exc).__name__,
                )
                summary = "行情回填暂不可用，将稍后重试"
            deferred = _defer_market_warmup(partial, summary)
            await _save_execution_result(deps, execution["id"], deferred)
            return {"assessment": deferred}
        if not assessment.get("symbols"):
            assessment["researchStatus"] = "complete"
        await store.one(
            deps.pool,
            "UPDATE trade_agent_strategy_execution SET result=%s WHERE id=%s RETURNING id",
            (Jsonb(assessment), execution["id"]),
        )
        return {"assessment": assessment}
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
            request = (
                deps.ingest.bars(symbol, 130, str(execution["id"]))
                if definition.adjust == "qfq"
                else deps.ingest.bars(symbol, 130, str(execution["id"]), adjust="raw")
            )
            bars = await asyncio.wait_for(
                request,
                min(MARKET_QUERY_SECONDS, max(0, ctx.deadline - time.monotonic() - 30)),
            )
            valid = bool(
                bars
                and expected
                and bars[-1].trade_date.isoformat() == expected
                and all(b.adjusted == (definition.adjust == "qfq") for b in bars)
            )
            evaluation = evaluate_definition(definition, bars if valid else [])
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
        "adjust": definition.adjust,
    }
    stale = any(item.get("missing") for item in entries)
    if stale and execution["slot"].startswith("daily:"):
        now = datetime.now(UTC)
        if (now - scheduled).total_seconds() < 1800:
            assessment["defer"] = True
            assessment["retryAfter"] = int(now.timestamp() * 1000) + 60000
    await _save_execution_result(deps, execution["id"], assessment)
    return {"assessment": assessment}


async def _save_execution_result(deps: RunDeps, execution_id: int, result: dict[str, Any]) -> None:
    await store.one(
        deps.pool,
        "UPDATE trade_agent_strategy_execution SET result=%s WHERE id=%s RETURNING id",
        (Jsonb(result), execution_id),
    )


def _defer_market_warmup(previous: dict[str, Any], summary: str) -> dict[str, Any]:
    attempts = int(previous.get("warmupAttempts", 0)) + 1
    assessment = {
        **previous,
        "outcome": "insufficient_data",
        "summary": summary,
        # While warming up, defer downstream research. Once the bounded warmup window expires,
        # continue with the verified covered candidates instead of dropping them and timing out.
        "symbols": list(previous.get("symbols", [])) if attempts > 180 else [],
        "defer": attempts <= 180,
        "retryAfter": int(datetime.now(UTC).timestamp() * 1000) + 60_000,
        "warmupAttempts": attempts,
        "warmupStatus": "running" if attempts <= 180 else "incomplete",
    }
    if attempts > 180:
        assessment["summary"] = "全市场行情预热超过3小时仍未完成，请检查数据源同步状态"
        assessment.pop("retryAfter", None)
    return assessment


async def research(state: ExecutionState, runtime: Runtime[ExecutionContext]) -> dict[str, Any]:
    ctx = runtime.context
    assessment = state["assessment"]
    if assessment.get("stop") or assessment.get("defer") or not assessment.get("symbols"):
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
