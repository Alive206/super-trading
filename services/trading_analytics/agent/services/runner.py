"""Run execution: one background task per run.

Lifecycle: queued -> running -> succeeded | failed. Every exit path writes a final status, so no run
stays queued or running after its task ends. A restart marks leftovers as interrupted (see
store.runs.interrupt_stale_runs).

Secrets: the API key is read from the user service, given to the chat model only, and redacted from
any error text before it is stored or logged. It is never written to the run record, the events, or
the graph config.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any

from agent.clients.ingest import IngestClient
from agent.clients.llm import UnsafeBaseURL, build_chat_model
from agent.clients.user import NoLLMConfigError, UserClient
from agent.graph.nodes import build_graph
from agent.graph.runtime import RunContext
from agent.services.history import load_history
from agent.store import runs
from shared.db import Connectable

log = logging.getLogger(__name__)

REDACTED = "[REDACTED]"
MAX_ERROR_CHARS = 300


@dataclass
class RunDeps:
    pool: Connectable
    user: UserClient
    ingest: IngestClient
    checkpointer: Any  # AsyncPostgresSaver in production, MemorySaver in tests


def redact(text: str, secrets: list[str]) -> str:
    """Replace every known secret in text.

    Empty secrets are skipped: an empty string would match between every character.
    """
    out = text
    for s in secrets:
        if s:
            out = out.replace(s, REDACTED)
    return out


def _short(text: str) -> str:
    return text if len(text) <= MAX_ERROR_CHARS else text[:MAX_ERROR_CHARS] + "…"


async def execute(deps: RunDeps, run: runs.RunRecord, model_main: str | None = None,
                  *, assessment: dict[str, Any] | None = None,
                  deadline: float | None = None) -> None:
    """Run one analysis to completion and record every outcome. Never raises."""
    secrets: list[str] = []
    try:
        await runs.set_status(deps.pool, run.id, "running")
        await runs.append_event(deps.pool, run.id, "status", {"status": "running"})

        cfg = await deps.user.effective_llm_config(run.user_id, request_id=str(run.id))
        secrets.append(cfg.api_key)
        model_name = run.requested_model or model_main or cfg.model_main
        llm = build_chat_model(cfg, model_name)
        await runs.set_status(deps.pool, run.id, "running", model=model_name)

        graph = build_graph(deps.checkpointer)
        config = {"configurable": {"thread_id": f"run-{run.id}"}, "recursion_limit": 64}
        context = RunContext(
            llm=llm, ingest=deps.ingest, user=deps.user, user_id=run.user_id,
            request_id=str(run.id), history=await load_history(deps.pool, run),
            clean=lambda value: redact(value, secrets),
            redaction_tail=max(256, len(cfg.api_key) + 1),
            execution_mode="background" if assessment is not None else "interactive",
            strategy_assessment=assessment,
        )
        if deadline is not None:
            context.deadline = deadline
        state = {"question": run.question, "symbols": list(run.symbols)}

        initial_events = await runs.events_after(deps.pool, run.id, 0)
        if any(e.event_type == "chart_client" for e in initial_events):

            async def chart_feedback(chart_id: str) -> str:
                for _ in range(30):
                    events = await runs.events_after(deps.pool, run.id, 0)
                    receipt = next(
                        (
                            e
                            for e in events
                            if e.event_type == "chart_result"
                            and e.payload.get("chartId") == chart_id
                        ),
                        None,
                    )
                    if receipt:
                        if receipt.payload["status"] == "applied":
                            return "主图已应用指标及绘图"
                        return (
                            "浏览器已渲染"
                            if receipt.payload["status"] == "rendered"
                            else "浏览器渲染失败，仅使用计算结果"
                        )
                    await asyncio.sleep(0.2)
                return "浏览器回执超时，仅使用计算结果"

            context.chart_feedback = chart_feedback

        async for mode, payload in graph.astream(
            state, config, context=context, stream_mode=["updates", "custom"]
        ):
            if mode == "custom":
                # Stream charts immediately so browser receipts can unblock the research node.
                if isinstance(payload, dict) and payload.get("type") == "token":
                    await runs.append_event(
                        deps.pool, run.id, "token", {"text": str(payload.get("text", ""))}
                    )
                elif isinstance(payload, dict) and payload.get("type") in {
                    "chart",
                    "trace",
                    "draft_reset",
                }:
                    await runs.append_event(deps.pool, run.id, payload["type"], payload)
                continue
            for node in payload:
                await runs.append_event(deps.pool, run.id, "node", {"node": node})

        final = await _final_state(graph, config)
        answer = final.get("final", "")
        result = {
            "answer": answer,
            "confidence": final.get("confidence"),
            "evidence": final.get("evidence", []),
            "notes": final.get("notes", []),
            "chartIds": final.get("chart_ids", []),
            "validation": final.get("validation", {}),
            "usage": final.get("usage", {}),
            "symbols": final.get("symbols", []),
        }
        await runs.append_event(deps.pool, run.id, "trace", {
            "id": "persist", "callId": "persist", "kind": "node", "node": "persist",
            "time": int(time.time() * 1000), "title": "保存分析结果",
            "status": "running", "message": "保存答案与证据",
        })
        await runs.complete_run_with_reply(
            deps.pool,
            run.id,
            run.conversation_id,
            answer=answer,
            confidence=final.get("confidence"),
            result=result,
        )
        await runs.append_event(deps.pool, run.id, "trace", {
            "id": "persist", "callId": "persist", "kind": "node", "node": "persist",
            "time": int(time.time() * 1000), "title": "保存分析结果",
            "status": "completed", "message": "答案与证据已保存",
            "result": {"runId": run.id},
        })
        await runs.append_event(deps.pool, run.id, "done", {"confidence": final.get("confidence")})
    except NoLLMConfigError:
        await _fail(
            deps,
            run.id,
            "未配置模型：请在设置中填写 API Key，或由管理员设置系统默认",
            secrets,
        )
    except UnsafeBaseURL as exc:
        await _fail(deps, run.id, f"模型地址未通过安全校验：{exc}", secrets)
    except asyncio.CancelledError:
        await _fail(deps, run.id, "运行被取消", secrets)
        raise
    except Exception as exc:
        log.error("run %s failed: %s", run.id, type(exc).__name__)
        await _fail(deps, run.id, f"运行失败：{type(exc).__name__}", secrets, detail=str(exc))


async def _final_state(graph: Any, config: dict[str, Any]) -> dict[str, Any]:
    snapshot = await graph.aget_state(config)
    values: dict[str, Any] = dict(snapshot.values)
    return values


async def _fail(
    deps: RunDeps,
    run_id: int,
    message: str,
    secrets: list[str],
    detail: str | None = None,
) -> None:
    """Record a failure. The detail is redacted and shortened before it reaches the database."""
    stored = message
    if detail:
        stored = f"{message}（{_short(redact(detail, secrets))}）"
    stored = redact(stored, secrets)
    events = await runs.events_after(deps.pool, run_id, 0)
    latest = {e.payload["id"]: e.payload for e in events
              if e.event_type == "trace" and "id" in e.payload}
    for step in latest.values():
        if step.get("status") == "running":
            await runs.append_event(deps.pool, run_id, "trace", {
                **step, "status": "failed", "message": "运行已结束，此步骤未完成",
                "time": int(time.time() * 1000),
            })
    await runs.set_status(deps.pool, run_id, "failed", error=stored, finished=True)
    await runs.append_event(deps.pool, run_id, "error", {"message": stored})
