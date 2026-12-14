from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from psycopg.types.json import Jsonb

from agent.clients.llm import build_chat_model
from agent.graph.runtime import RunContext
from agent.services.runner import RunDeps, redact
from agent.store import strategies as store
from agent.strategies.compiler import build_compiler
from agent.strategies.defaults import trend_preset
from agent.strategies.execution import ExecutionContext, build_execution_graph
from agent.strategies.rules import Definition
from shared.strategy_rules import describe_definition

log = logging.getLogger(__name__)


class StrategyService:
    def __init__(self, deps: RunDeps) -> None:
        self.deps = deps

    async def compile(self, draft: dict[str, Any]) -> None:
        secret = ""
        try:
            await store.draft_event(
                self.deps.pool, draft["id"], {"status": "running", "node": "resolve_symbols"}
            )
            preset = trend_preset(draft["prompt"])
            if preset:
                await store.finish_draft(
                    self.deps.pool,
                    draft["id"],
                    {
                        "status": "ready",
                        "definition": preset.model_dump(),
                        "explanation": describe_definition(preset),
                        "assumptions": preset.assumptions,
                        "questions": [],
                    },
                )
                return
            cfg = await self.deps.user.effective_llm_config(draft["user_id"], str(draft["id"]))
            secret = cfg.api_key
            llm = await asyncio.to_thread(build_chat_model, cfg, cfg.model_main)
            async with asyncio.timeout(90):
                result: dict[str, Any] = {}
                async for mode, payload in build_compiler().astream(
                    {"prompt": draft["prompt"]},
                    context=RunContext(
                        llm,
                        self.deps.ingest,
                        f"draft-{draft['id']}",
                        user=self.deps.user,
                        user_id=draft["user_id"],
                        clean=lambda text: redact(text, [secret]),
                    ),
                    stream_mode=["updates", "custom"],
                ):
                    if mode == "custom":
                        await store.draft_event(self.deps.pool, draft["id"], payload)
                    else:
                        for update in payload.values():
                            if update and "result" in update:
                                result = update
            await store.finish_draft(self.deps.pool, draft["id"], result["result"])
        except asyncio.CancelledError:
            await store.finish_draft(
                self.deps.pool,
                draft["id"],
                {"status": "failed", "questions": ["生成被中断，请重试"]},
            )
            raise
        except Exception:
            await store.finish_draft(
                self.deps.pool,
                draft["id"],
                {"status": "failed", "questions": ["策略生成失败，请检查模型配置及数据服务后重试"]},
            )

    async def execute(self, execution: dict[str, Any]) -> None:
        version: int | None = None
        phase = "loading strategy definition"
        try:
            if execution["settings"]["email_enabled"]:
                try:
                    contact = await self.deps.user.notification_contact(
                        execution["user_id"], str(execution["id"])
                    )
                    if contact.get("emailVerified"):
                        version = int(contact["emailVersion"])
                except Exception:
                    pass  # Contact lookup must not prevent market analysis.
            row = await store.one(
                self.deps.pool,
                "SELECT definition FROM trade_agent_strategy_revision "
                "WHERE strategy_id=%s AND version=%s",
                (execution["strategy_id"], execution["version"]),
            )
            assert row
            phase = "evaluating strategy and market data"
            async with asyncio.timeout(180):
                result = await build_execution_graph().ainvoke(
                    {},
                    context=ExecutionContext(
                        self.deps, execution, Definition.model_validate(row["definition"])
                    ),
                )
            assessment = result["assessment"]
            if assessment.get("defer"):
                await store.one(
                    self.deps.pool,
                    "UPDATE trade_agent_strategy_execution SET status='queued',result=%s "
                    "WHERE id=%s RETURNING id",
                    (Jsonb(assessment), execution["id"]),
                )
                return
            status = assessment.get("stop", "succeeded")
            if assessment.get("outcome") == "insufficient_data":
                status = "limited"
            if assessment.get("researchStatus") in {"failed", "limited"}:
                status = "limited"
                assessment["summary"] += (
                    "；报告未通过证据校验"
                    if assessment["researchStatus"] == "limited"
                    else "；研究报告未完成，规则结果已保存"
                )
            if assessment.get("coverage") and assessment.get("rankingScope") == "covered":
                status = "limited"
            await store.finish_execution(
                self.deps.pool, execution["id"], status, assessment, contact_version=version
            )
        except asyncio.CancelledError:
            saved = await store.one(
                self.deps.pool,
                "SELECT result FROM trade_agent_strategy_execution WHERE id=%s",
                (execution["id"],),
            )
            await store.finish_execution(
                self.deps.pool,
                execution["id"],
                "interrupted",
                (saved or {}).get("result") or {},
                "运行被中断",
                version,
            )
            raise
        except Exception as exc:
            log.error(
                "strategy execution %s failed in %s: %s",
                execution.get("id"),
                phase,
                type(exc).__name__,
            )
            saved = await store.one(
                self.deps.pool,
                "SELECT result FROM trade_agent_strategy_execution WHERE id=%s",
                (execution["id"],),
            )
            partial = (saved or {}).get("result") or {}
            await store.finish_execution(
                self.deps.pool,
                execution["id"],
                "limited" if partial else "failed",
                partial,
                "策略执行失败，请检查数据与模型服务",
                version,
            )

    async def worker(self) -> None:
        while True:
            try:
                interactive = await store.one(
                    self.deps.pool,
                    "SELECT 1 AS active FROM trade_agent_run r "
                    "WHERE status IN ('queued','running') "
                    "AND NOT EXISTS(SELECT 1 FROM trade_agent_strategy_execution e "
                    "WHERE e.run_id=r.id) "
                    "LIMIT 1",
                    (),
                )
                if interactive:
                    await asyncio.sleep(2)
                    continue
                draft = await store.one(
                    self.deps.pool,
                    "UPDATE trade_agent_strategy_draft SET status='running' WHERE id=("
                    "SELECT id FROM trade_agent_strategy_draft WHERE status='queued' "
                    "ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *",
                    (),
                )
                if draft:
                    await self.compile(draft)
                    continue
                execution = await store.claim_execution(self.deps.pool)
                if execution:
                    await self.execute(execution)
                    continue
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.error("strategy worker failed: %s", type(exc).__name__)
            await asyncio.sleep(2)

    async def scheduler(self) -> None:
        while True:
            try:
                await store.schedule_due(self.deps.pool, datetime.now(UTC))
            except Exception as exc:
                log.error("strategy scheduler failed: %s", type(exc).__name__)
            await asyncio.sleep(10)
