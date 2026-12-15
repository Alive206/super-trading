"""Read-only market grounding and chronological checks for generated factor hypotheses."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any, TypedDict

from langgraph.runtime import Runtime

from agent.graph.events import trace
from agent.graph.runtime import RunContext
from shared.strategy_rules import SHANGHAI, Definition, evaluate_definition, required_samples


class CompileState(TypedDict, total=False):
    prompt: str
    candidates: list[dict[str, Any]]
    result: dict[str, Any]
    queries: list[str]
    evidence: list[dict[str, Any]]
    missing: list[str]


async def collect_market(state: CompileState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    ctx = runtime.context
    trace(
        "collect_market", "调查市场信息", "running", "读取指数及相关标的数据", node="collect_market"
    )
    evidence: list[dict[str, Any]] = []
    missing: list[str] = []
    semaphore = asyncio.Semaphore(3)

    async def read(kind: str, symbol: str = "") -> None:
        async with semaphore:
            try:
                async with asyncio.timeout(min(20, max(0.1, ctx.remaining() - 90))):
                    if kind == "indices":
                        data = await ctx.ingest.overview("indices", ctx.request_id)
                    elif kind == "bars":
                        bars = await ctx.ingest.bars(symbol, 260, ctx.request_id, adjust="raw")
                        if not bars:
                            raise ValueError("empty history")
                        ctx.datasets[symbol] = bars
                        data = {
                            "adjust": "raw",
                            "dataDate": bars[-1].trade_date.isoformat(),
                            "bars": [
                                {
                                    "date": b.trade_date.isoformat(),
                                    "close": b.close,
                                    "high": b.high,
                                    "low": b.low,
                                    "volume": b.volume,
                                }
                                for b in bars[-40:]
                            ],
                        }
                    else:
                        data = await ctx.ingest.snapshot(symbol, kind, ctx.request_id)
                    if not isinstance(data, dict) or not data:
                        raise ValueError("invalid response")
                    # Bound provider payloads; secrets are redacted before any state/event write.
                    encoded = ctx.clean(json.dumps(data, ensure_ascii=False, default=str))
                    if len(encoded) > 12000:
                        raise ValueError("oversize response")
                    evidence.append(
                        {
                            "id": f"market-{kind}-{symbol or 'overview'}",
                            "kind": kind,
                            "symbol": symbol or None,
                            "source": "ingest",
                            "retrievedAt": datetime.now(SHANGHAI).isoformat(),
                            "data": json.loads(encoded),
                        }
                    )
            except Exception:
                missing.append(f"{symbol or '市场'}：{kind} 数据不可用或超出预算")

    # Ambiguous search hits are alternatives, never confirmed analysis subjects.
    symbols = list(
        dict.fromkeys(
            c["symbol"]
            for c in state.get("candidates", [])
            if c["symbol"] in state["prompt"] or c.get("name", "") in state.get("queries", [])
        )
    )[:2]
    if not symbols and ctx.user is not None and "自选" in state["prompt"]:
        try:
            symbols = (await asyncio.wait_for(ctx.user.watchlist(ctx.user_id, ctx.request_id), 5))[
                :2
            ]
        except Exception:
            missing.append("自选股读取失败")
    await asyncio.gather(read("indices"), *(read("bars", s) for s in symbols))
    kinds = []
    if any(term in state["prompt"] for term in ("估值", "财务", "成长", "盈利", "价值")):
        kinds.append("financials")
    if "资金" in state["prompt"]:
        kinds.append("flows")
    await asyncio.gather(*(read(kind, s) for s in symbols for kind in kinds))
    trace(
        "collect_market",
        "调查市场信息",
        "completed",
        f"取得{len(evidence)}项资料，{len(missing)}项缺口",
        node="collect_market",
    )
    return {"evidence": evidence, "missing": missing}


async def validate_draft(state: CompileState, runtime: Runtime[RunContext]) -> dict[str, Any]:
    result = state["result"]
    if result.get("status") != "ready":
        return {}
    ctx = runtime.context
    definition = Definition.model_validate(result["definition"])
    known = {e["id"] for e in state.get("evidence", [])}
    if not known or any(
        not f.evidenceIds or not set(f.evidenceIds) <= known for f in definition.factors
    ):
        return {
            "result": {
                "status": "failed",
                "questions": ["市场依据不足或因子引用无效，请稍后重新生成"],
            }
        }
    today = ctx.today or datetime.now(SHANGHAI).date()
    validation: dict[str, Any] = {
        "status": "unvalidated",
        "method": "chronological_descriptive_check",
        "note": "同一历史样本可能参与因子设计，仅作描述性检查，不代表样本外验证或收益保证。",
        "items": [],
    }
    trace(
        "validate_factors",
        "计算因子并检查历史",
        "running",
        "按历史时点计算，禁止使用未来行情",
        node="validate_draft",
    )
    if definition.universe.type == "market":
        try:
            validation["screen"] = await asyncio.wait_for(
                ctx.ingest.screen(definition.model_dump(), today.isoformat(), ctx.request_id),
                min(60, max(0.1, ctx.remaining() - 30)),
            )
        except Exception:
            validation["screenMissing"] = "全市场试算暂不可用；未以个股样本代替全市场结果"
    else:
        symbols = definition.universe.symbols
        if definition.universe.type == "watchlist" and ctx.user is not None:
            symbols = (await asyncio.wait_for(ctx.user.watchlist(ctx.user_id, ctx.request_id), 5))[
                :5
            ]
        for symbol in symbols:
            try:
                bars = ctx.datasets.get(symbol) if definition.adjust == "raw" else None
                if bars is None:
                    bars = await asyncio.wait_for(
                        ctx.ingest.bars(symbol, 260, ctx.request_id, adjust=definition.adjust),
                        min(60, max(0.1, ctx.remaining() - 30)),
                    )
                assert bars is not None
                bars = [b for b in bars if b.trade_date <= today]
                if not bars or any(b.adjusted != (definition.adjust == "qfq") for b in bars):
                    raise ValueError("history or adjustment missing")
                needed = required_samples(definition)
                observations, triggered, forward = 0, 0, []
                for end in range(needed, len(bars) - 5 + 1):
                    item = evaluate_definition(definition, bars[:end])
                    if item["value"] is None:
                        continue
                    observations += 1
                    if item["value"]:
                        triggered += 1
                        if bars[end - 1].close > 0:
                            forward.append((bars[end + 4].close / bars[end - 1].close - 1) * 100)
                validation["items"].append(
                    {
                        "symbol": symbol,
                        "dataDate": bars[-1].trade_date.isoformat(),
                        "observations": observations,
                        "triggered": triggered,
                        "meanForward5SessionReturnPct": sum(forward) / len(forward)
                        if forward
                        else None,
                        "latest": evaluate_definition(definition, bars),
                    }
                )
            except Exception:
                validation["items"].append(
                    {"symbol": symbol, "missing": "历史检查数据不足或预算耗尽"}
                )
    if any(i.get("observations", 0) for i in validation["items"]):
        validation["status"] = "descriptive_only"
    trace(
        "validate_factors",
        "计算因子并检查历史",
        "completed",
        "检查结果与数据限制已保存",
        node="validate_draft",
    )
    review = {
        "evidence": result.get("evidence", []),
        "missing": result.get("missing", []),
        "validation": validation,
    }
    definition.generationReview = review
    return {"result": {**result, "definition": definition.model_dump(), **review}}
