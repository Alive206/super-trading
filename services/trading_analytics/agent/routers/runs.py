"""HTTP routes for agent conversations and runs.

Traffic reaches these routes through traefik, which validates the JWT with iam and injects
X-User-Id. Traefik strips any client-supplied identity header first, and the service checks the
internal secret, so the X-User-Id value here is trusted.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import Any, Literal, Protocol

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from agent.clients.catalog import fetch_available_models
from agent.clients.user import LLMConfig, NoLLMConfigError, UserClient
from agent.store import runs
from shared.db import Connectable
from shared.http import CODE_BAD_REQUEST, CODE_CONFLICT, CODE_INTERNAL, AppError, ok

SSE_KEEPALIVE_SECONDS = 15.0
SSE_POLL_SECONDS = 0.1
MAX_QUESTION_CHARS = 2000
MAX_SYMBOLS = 5
MAX_TITLE_CHARS = 100
DEFAULT_TITLE = "新对话"
MAX_LIST_LIMIT = 100
MAX_MESSAGE_LIMIT = 500
_SYMBOL_RE = re.compile(r"^\d{6}\.(SH|SZ|BJ)$")
_CLIENT_REQUEST_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")


class RunStarter(Protocol):
    def start(self, run: runs.RunRecord) -> None: ...


class MessageIn(BaseModel):
    clientRequestId: str = Field(min_length=1, max_length=64)
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    symbols: list[str] = Field(default_factory=list, max_length=MAX_SYMBOLS)
    model: str | None = Field(default=None, max_length=100)
    chartClient: bool = False


class ChartReceipt(BaseModel):
    status: Literal["rendered", "applied", "failed"]


class ModelDiscoveryIn(BaseModel):
    baseUrl: str = Field(min_length=1, max_length=2048)
    apiKey: str = Field(default="", max_length=4096, repr=False)
    apiProtocol: Literal[
        "openai-chat-completions", "openai-responses", "anthropic-messages", "gemini-api"
    ] = "openai-responses"


class ConversationIn(BaseModel):
    title: str | None = Field(default=None, max_length=MAX_TITLE_CHARS)


class ConversationPatch(BaseModel):
    title: str = Field(min_length=1, max_length=MAX_TITLE_CHARS)


def _conversation_view(c: runs.ConversationRecord) -> dict[str, Any]:
    return {
        "id": c.id,
        "title": c.title,
        "createdAt": c.created_at.isoformat(),
        "updatedAt": c.updated_at.isoformat(),
    }


def _message_view(m: runs.MessageRecord) -> dict[str, Any]:
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content,
        "runId": m.run_id,
        "createdAt": m.created_at.isoformat(),
    }


def _user_id(x_user_id: str | None) -> int:
    if x_user_id is None or not x_user_id.isdigit():
        raise HTTPException(status_code=401, detail="missing or invalid X-User-Id")
    return int(x_user_id)


def _run_view(run: runs.RunRecord) -> dict[str, Any]:
    return {
        "runId": run.id,
        "conversationId": run.conversation_id,
        "symbols": run.symbols,
        "status": run.status,
        "model": run.model,
        "confidence": run.confidence,
        "result": run.result,
        "error": run.error,
        "createdAt": run.created_at.isoformat(),
        "finishedAt": run.finished_at.isoformat() if run.finished_at else None,
    }


def _envelope(code: int, msg: str, data: Any) -> JSONResponse:
    status = code if code >= 400 else 200
    return JSONResponse({"code": code, "msg": msg, "data": data}, status_code=status)


def build_router(pool: Connectable, starter: RunStarter) -> APIRouter:
    router = APIRouter(prefix="/internal/agent")

    @router.post("/models")
    async def discover_models(
        body: ModelDiscoveryIn,
        request: Request,
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    ) -> dict[str, Any]:
        user_id = _user_id(x_user_id)
        key = body.apiKey.strip()
        if not key:
            try:
                saved = await request.app.state.user_client.effective_llm_config(
                    user_id, "model-catalog"
                )
            except NoLLMConfigError as exc:
                raise AppError(409, CODE_CONFLICT, "请填写 API Key") from exc
            # A saved credential must never be forwarded to a different destination.
            if body.baseUrl.rstrip("/") != saved.base_url.rstrip("/"):
                raise AppError(400, CODE_BAD_REQUEST, "更换 API 地址时请重新填写 API Key")
            key = saved.api_key
        config = LLMConfig(
            base_url=body.baseUrl.strip(),
            api_key=key,
            api_protocol=body.apiProtocol,
            model_main="",
            model_fast="",
            source="preview",
        )
        try:
            models = await fetch_available_models(config)
        except ValueError as exc:
            raise AppError(400, CODE_BAD_REQUEST, "API 地址无效或不允许访问") from exc
        except Exception as exc:
            raise AppError(
                502, CODE_INTERNAL, "获取模型失败，请检查地址、密钥和服务商状态"
            ) from exc
        if not models:
            raise AppError(502, CODE_INTERNAL, "服务商未返回可用模型，请手动添加或检查接口")
        return ok({"items": models})

    @router.get("/models")
    async def list_available_models(
        request: Request,
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
        x_request_id: str | None = Header(default=None, alias="X-Request-Id"),
    ) -> dict[str, Any]:
        user_id = _user_id(x_user_id)
        user: UserClient = request.app.state.user_client
        try:
            config = await user.effective_llm_config(user_id, x_request_id or "model-catalog")
        except NoLLMConfigError as exc:
            raise AppError(409, CODE_CONFLICT, "请先配置模型 API 地址和 API Key") from exc
        try:
            models = await fetch_available_models(config)
        except ValueError as exc:
            raise AppError(400, CODE_BAD_REQUEST, str(exc)) from exc
        except Exception as exc:
            raise AppError(
                502,
                CODE_INTERNAL,
                "获取模型目录失败，请检查 API 地址、Key 和服务商兼容性",
            ) from exc
        return ok({"items": models})

    @router.post("/conversations", status_code=201)
    async def create_conversation(
        body: ConversationIn,
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    ) -> JSONResponse:
        user_id = _user_id(x_user_id)
        conv_id = await runs.create_conversation(pool, user_id, body.title or DEFAULT_TITLE)
        record = await runs.get_conversation(pool, user_id, conv_id)
        assert record is not None
        return JSONResponse(
            {"code": 0, "msg": "ok", "data": _conversation_view(record)}, status_code=201
        )

    @router.get("/conversations")
    async def list_conversations(
        limit: int = 50,
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    ) -> dict[str, Any]:
        user_id = _user_id(x_user_id)
        capped = min(max(limit, 1), MAX_LIST_LIMIT)
        records = await runs.list_conversations(pool, user_id, capped)
        return ok({"items": [_conversation_view(r) for r in records]})

    @router.get("/conversations/{conversation_id}/messages")
    async def list_messages(
        conversation_id: int,
        limit: int = 200,
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    ) -> dict[str, Any]:
        user_id = _user_id(x_user_id)
        if await runs.get_conversation(pool, user_id, conversation_id) is None:
            raise HTTPException(status_code=404, detail="会话不存在")
        capped = min(max(limit, 1), MAX_MESSAGE_LIMIT)
        records = await runs.list_messages(pool, conversation_id, capped)
        active = await runs.get_active_run(pool, conversation_id)
        return ok(
            {
                "items": [_message_view(m) for m in records],
                "activeRunId": active.id if active else None,
            }
        )

    @router.patch("/conversations/{conversation_id}", response_model=None)
    async def rename_conversation(
        conversation_id: int,
        body: ConversationPatch,
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    ) -> JSONResponse | dict[str, Any]:
        user_id = _user_id(x_user_id)
        title = body.title.strip()
        if not title:
            return _envelope(400, "标题不能为空", None)
        record = await runs.rename_conversation(pool, user_id, conversation_id, title)
        if record is None:
            raise HTTPException(status_code=404, detail="会话不存在")
        return ok(_conversation_view(record))

    @router.delete("/conversations/{conversation_id}")
    async def delete_conversation(
        conversation_id: int,
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    ) -> JSONResponse:
        user_id = _user_id(x_user_id)
        if await runs.get_conversation(pool, user_id, conversation_id) is None:
            return _envelope(404, "会话不存在", None)
        if await runs.has_active_run(pool, conversation_id):
            return _envelope(409, "该会话有进行中的运行，请等待完成后再删除", None)
        await runs.delete_conversation(pool, user_id, conversation_id)
        return _envelope(0, "ok", None)

    @router.post("/conversations/{conversation_id}/messages")
    async def post_message(
        conversation_id: int,
        body: MessageIn,
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    ) -> JSONResponse:
        user_id = _user_id(x_user_id)
        if not _CLIENT_REQUEST_RE.match(body.clientRequestId):
            return _envelope(400, "clientRequestId 格式错误", None)
        for s in body.symbols:
            if not _SYMBOL_RE.match(s):
                return _envelope(400, f"标的代码格式错误：{s}", None)
        if body.model is not None:
            body.model = body.model.strip()
            if not body.model:
                return _envelope(400, "模型 ID 不能为空", None)

        if await runs.get_conversation(pool, user_id, conversation_id) is None:
            return _envelope(404, "会话不存在", None)

        try:
            run, created = await runs.create_run_with_message(
                pool,
                user_id=user_id,
                conversation_id=conversation_id,
                client_request_id=body.clientRequestId,
                question=body.question,
                symbols=body.symbols,
                requested_model=body.model,
            )
        except runs.ActiveRunConflictError:
            return _envelope(409, "该会话已有进行中的运行，请等待完成", None)

        if created:
            if body.chartClient:
                await runs.append_event(pool, run.id, "chart_client", {"enabled": True})
            starter.start(run)
            return JSONResponse(
                {"code": 0, "msg": "ok", "data": {"runId": run.id, "status": run.status}},
                status_code=202,
            )
        return JSONResponse(
            {"code": 0, "msg": "ok", "data": {"runId": run.id, "status": run.status}},
            status_code=200,
        )

    @router.get("/runs/{run_id}")
    async def get_run(
        run_id: int,
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    ) -> dict[str, Any]:
        user_id = _user_id(x_user_id)
        run = await runs.get_run(pool, user_id, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="运行不存在")
        view = _run_view(run)
        view["charts"] = await runs.chart_artifacts(pool, run_id)
        view["trace"] = await runs.trace_events(pool, run_id)
        return ok(view)

    @router.post("/runs/{run_id}/charts/{chart_id}/result")
    async def chart_result(
        run_id: int,
        chart_id: str,
        body: ChartReceipt,
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    ) -> dict[str, Any]:
        if await runs.get_run(pool, _user_id(x_user_id), run_id) is None:
            raise HTTPException(status_code=404, detail="运行不存在")
        if not await runs.acknowledge_chart(pool, run_id, chart_id, body.status):
            raise HTTPException(status_code=404, detail="分析图不存在")
        return ok({"chartId": chart_id})

    @router.get("/runs/{run_id}/events")
    async def stream_events(
        run_id: int,
        request: Request,
        x_user_id: str | None = Header(default=None, alias="X-User-Id"),
        last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    ) -> StreamingResponse:
        user_id = _user_id(x_user_id)
        if await runs.get_run(pool, user_id, run_id) is None:
            raise HTTPException(status_code=404, detail="运行不存在")
        after = _parse_seq(last_event_id)
        return StreamingResponse(
            _event_stream(pool, run_id, after, request),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
        )

    return router


def _parse_seq(value: str | None) -> int:
    if value is None:
        return 0
    try:
        seq = int(value)
    except ValueError:
        return 0
    return max(seq, 0)


async def _event_stream(
    pool: Connectable, run_id: int, after: int, request: Request
) -> AsyncIterator[str]:
    """Replay events after `after`, then poll until the run finishes or the client leaves."""
    cursor = after
    yield ": connected\n\n"
    idle = 0.0
    while True:
        if await request.is_disconnected():
            return
        events = await runs.events_after(pool, run_id, cursor)
        for e in events:
            cursor = e.seq
            payload = json.dumps(e.payload, ensure_ascii=False)
            yield f"id: {e.seq}\nevent: {e.event_type}\ndata: {payload}\n\n"
        if events:
            idle = 0.0
            if any(e.event_type in {"done", "error"} for e in events):
                return
        else:
            idle += SSE_POLL_SECONDS
            if idle >= SSE_KEEPALIVE_SECONDS:
                yield ": keepalive\n\n"
                idle = 0.0
            run = await runs.get_run_by_id(pool, run_id)
            if run is not None and run.status in {"succeeded", "failed", "interrupted"}:
                return
        await asyncio.sleep(SSE_POLL_SECONDS)
