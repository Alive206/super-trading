from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from agent.clients.user import UserClient
from agent.store import strategies as store
from agent.strategies.rules import Definition, next_due
from shared.db import Connectable
from shared.http import AppError, ok
from shared.settings import settings
from shared.strategy_rules import describe_definition

Identity = Annotated[str | None, Header(alias="X-User-Id")]
RequestID = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


def user_id(value: str | None) -> int:
    if not value or not value.isdigit() or int(value) <= 0:
        raise AppError(401, 40100, "请先登录")
    return int(value)


class DraftIn(BaseModel):
    clientRequestId: RequestID
    prompt: str = Field(min_length=5, max_length=4000)


class CreateIn(BaseModel):
    clientRequestId: RequestID
    draftId: int = Field(gt=0)
    status: Literal["draft", "enabled"] = "draft"
    scheduleTime: str = "16:00"
    tradingDaysOnly: bool = True
    emailEnabled: bool = False
    notifyMode: Literal["always", "triggered"] = "always"


class UpdateIn(BaseModel):
    expectedVersion: int = Field(gt=0)
    draftId: int | None = Field(default=None, gt=0)
    status: Literal["draft", "enabled", "paused", "archived"] | None = None
    scheduleTime: str | None = None
    tradingDaysOnly: bool | None = None
    emailEnabled: bool | None = None
    notifyMode: Literal["always", "triggered"] | None = None


class RunIn(BaseModel):
    clientRequestId: RequestID


class ReadIn(BaseModel):
    throughId: int = Field(ge=0)


def strategy_view(row: dict[str, Any]) -> dict[str, Any]:
    definition = row.get("definition")
    return {
        **row,
        "explanation": describe_definition(Definition.model_validate(definition))
        if definition
        else "",
    }


def build_router(pool: Connectable, user: UserClient) -> APIRouter:
    router = APIRouter(prefix="/internal/agent")

    async def check_email(uid: int, enabled: bool) -> None:
        if enabled:
            if not settings.mail_available:
                raise AppError(400, 40000, "邮件服务尚未配置")
            contact = await user.notification_contact(uid, "strategy-config")
            if not contact.get("emailVerified"):
                raise AppError(400, 40000, "请先在账号设置中验证邮箱")

    @router.post("/strategy-drafts", status_code=202)
    async def create_draft(body: DraftIn, x_user_id: Identity = None) -> JSONResponse:
        uid = user_id(x_user_id)
        # Bounded durable admission; existing idempotency keys remain retrievable.
        existing = await store.one(
            pool,
            "SELECT * FROM trade_agent_strategy_draft WHERE user_id=%s AND client_request_id=%s",
            (uid, body.clientRequestId),
        )
        if not existing:
            count = await store.one(
                pool,
                "SELECT count(*) AS n FROM trade_agent_strategy_draft "
                "WHERE user_id=%s AND status IN ('queued','running')",
                (uid,),
            )
            if count and count["n"] >= 3:
                raise AppError(409, 40900, "已有待生成策略，请等待完成")
        draft = existing or await store.create_draft(
            pool, uid, body.clientRequestId, body.prompt.strip()
        )
        return JSONResponse(ok({**draft, "jobId": draft["id"]}), status_code=202)

    @router.get("/strategy-drafts/{draft_id}")
    async def get_draft(draft_id: int, x_user_id: Identity = None) -> dict[str, Any]:
        row = await store.one(
            pool,
            "SELECT * FROM trade_agent_strategy_draft WHERE id=%s AND user_id=%s",
            (draft_id, user_id(x_user_id)),
        )
        if not row:
            raise AppError(404, 40400, "策略草稿不存在")
        return ok({**row, "jobId": row["id"]})

    @router.get("/strategy-drafts/{draft_id}/events")
    async def draft_events(
        draft_id: int,
        request: Request,
        x_user_id: Identity = None,
        last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    ) -> StreamingResponse:
        await get_draft(draft_id, x_user_id)
        after = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0

        async def stream() -> AsyncIterator[str]:
            cursor = after
            while not await request.is_disconnected():
                events = await store.many(
                    pool,
                    "SELECT seq,payload FROM trade_agent_strategy_draft_event "
                    "WHERE draft_id=%s AND seq>%s ORDER BY seq LIMIT 100",
                    (draft_id, cursor),
                )
                for event in events:
                    cursor = event["seq"]
                    data = json.dumps(event["payload"], ensure_ascii=False)
                    yield f"id: {cursor}\nevent: status\ndata: {data}\n\n"
                draft = await store.one(
                    pool, "SELECT status FROM trade_agent_strategy_draft WHERE id=%s", (draft_id,)
                )
                if draft and draft["status"] not in {"queued", "running"}:
                    return
                yield ": keepalive\n\n"
                await asyncio.sleep(1)

        return StreamingResponse(
            stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
        )

    @router.post("/strategies")
    async def create_strategy(body: CreateIn, x_user_id: Identity = None) -> dict[str, Any]:
        uid = user_id(x_user_id)
        try:
            next_due(body.scheduleTime, datetime.now(UTC))
        except ValueError as exc:
            raise AppError(400, 40000, str(exc)) from exc
        await check_email(uid, body.emailEnabled)
        row = await store.create_strategy(pool, uid, body.model_dump())
        return ok(strategy_view(await store.strategy(pool, uid, row["id"])))

    @router.get("/strategies")
    async def strategies(
        x_user_id: Identity = None,
        page: int = Query(1, ge=1),
        pageSize: int = Query(20, ge=1, le=200),
    ) -> dict[str, Any]:
        uid = user_id(x_user_id)
        rows = await store.many(
            pool,
            "SELECT s.*,r.definition FROM trade_agent_strategy s "
            "JOIN trade_agent_strategy_revision r ON r.strategy_id=s.id AND r.version=s.version "
            "WHERE s.user_id=%s ORDER BY s.updated_at DESC,s.id DESC LIMIT %s OFFSET %s",
            (uid, pageSize, (page - 1) * pageSize),
        )
        total = await store.one(
            pool, "SELECT count(*) AS n FROM trade_agent_strategy WHERE user_id=%s", (uid,)
        )
        return ok(
            {
                "items": [strategy_view(row) for row in rows],
                "total": total["n"] if total else 0,
                "page": page,
                "pageSize": pageSize,
                "mailAvailable": settings.mail_available,
            }
        )

    @router.get("/strategies/{sid}")
    async def get_strategy(sid: int, x_user_id: Identity = None) -> dict[str, Any]:
        return ok(strategy_view(await store.strategy(pool, user_id(x_user_id), sid)))

    @router.patch("/strategies/{sid}")
    async def update_strategy(
        sid: int, body: UpdateIn, x_user_id: Identity = None
    ) -> dict[str, Any]:
        uid = user_id(x_user_id)
        await store.strategy(pool, uid, sid)
        data = body.model_dump(exclude_none=True)
        if body.scheduleTime:
            try:
                next_due(body.scheduleTime, datetime.now(UTC))
            except ValueError as exc:
                raise AppError(400, 40000, str(exc)) from exc
        await check_email(uid, body.emailEnabled is True)
        await store.update_strategy(pool, uid, sid, data)
        return ok(strategy_view(await store.strategy(pool, uid, sid)))

    @router.post("/strategies/{sid}/runs", status_code=202)
    async def execute_strategy(sid: int, body: RunIn, x_user_id: Identity = None) -> JSONResponse:
        row = await store.enqueue(pool, user_id(x_user_id), sid, body.clientRequestId)
        return JSONResponse(ok({**row, "jobId": row["id"]}), status_code=202)

    @router.get("/strategies/{sid}/runs")
    async def executions(
        sid: int,
        x_user_id: Identity = None,
        page: int = Query(1, ge=1),
        pageSize: int = Query(20, ge=1, le=200),
    ) -> dict[str, Any]:
        uid = user_id(x_user_id)
        await store.strategy(pool, uid, sid)
        rows = await store.many(
            pool,
            "SELECT e.*,d.status AS delivery_status FROM trade_agent_strategy_execution e "
            "LEFT JOIN trade_agent_delivery d ON d.execution_id=e.id "
            "WHERE e.strategy_id=%s AND e.user_id=%s ORDER BY e.id DESC LIMIT %s OFFSET %s",
            (sid, uid, pageSize, (page - 1) * pageSize),
        )
        return ok({"items": rows, "page": page, "pageSize": pageSize})

    @router.get("/strategies/{sid}/runs/{eid}")
    async def execution(sid: int, eid: int, x_user_id: Identity = None) -> dict[str, Any]:
        row = await store.one(
            pool,
            "SELECT e.*,d.status AS delivery_status FROM trade_agent_strategy_execution e "
            "LEFT JOIN trade_agent_delivery d ON d.execution_id=e.id "
            "WHERE e.id=%s AND e.strategy_id=%s AND e.user_id=%s",
            (eid, sid, user_id(x_user_id)),
        )
        if not row:
            raise AppError(404, 40400, "策略运行不存在")
        return ok(row)

    @router.get("/notifications")
    async def notifications(
        x_user_id: Identity = None,
        page: int = Query(1, ge=1),
        pageSize: int = Query(20, ge=1, le=200),
        unread: bool = False,
    ) -> dict[str, Any]:
        uid = user_id(x_user_id)
        rows = await store.many(
            pool,
            "SELECT * FROM trade_agent_notification WHERE user_id=%s "
            "AND (NOT %s OR read_at IS NULL) ORDER BY id DESC LIMIT %s OFFSET %s",
            (uid, unread, pageSize, (page - 1) * pageSize),
        )
        count = await store.one(
            pool,
            "SELECT count(*) AS total,count(*) FILTER(WHERE read_at IS NULL) AS unread "
            "FROM trade_agent_notification WHERE user_id=%s",
            (uid,),
        )
        return ok(
            {
                "items": rows,
                "unreadCount": count["unread"] if count else 0,
                "total": count["total"] if count else 0,
            }
        )

    @router.get("/notifications/events")
    async def notification_events(
        request: Request,
        x_user_id: Identity = None,
        last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    ) -> StreamingResponse:
        uid = user_id(x_user_id)
        after = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0

        async def stream() -> AsyncIterator[str]:
            cursor = after
            while not await request.is_disconnected():
                rows = await store.many(
                    pool,
                    "SELECT * FROM trade_agent_notification WHERE user_id=%s "
                    "AND id>%s ORDER BY id LIMIT 100",
                    (uid, cursor),
                )
                for row in rows:
                    cursor = row["id"]
                    data = json.dumps(row, ensure_ascii=False)
                    yield f"id: {cursor}\nevent: notification\ndata: {data}\n\n"
                yield ": keepalive\n\n"
                await asyncio.sleep(3)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache, no-transform"},
        )

    @router.patch("/notifications/{nid}")
    async def read_notification(nid: int, x_user_id: Identity = None) -> dict[str, Any]:
        row = await store.one(
            pool,
            "UPDATE trade_agent_notification SET read_at=COALESCE(read_at,now()) "
            "WHERE id=%s AND user_id=%s RETURNING *",
            (nid, user_id(x_user_id)),
        )
        if not row:
            raise AppError(404, 40400, "消息不存在")
        return ok(row)

    @router.post("/notifications/read-all")
    async def read_all(body: ReadIn, x_user_id: Identity = None) -> dict[str, Any]:
        await store.many(
            pool,
            "UPDATE trade_agent_notification SET read_at=now() WHERE user_id=%s "
            "AND id<=%s AND read_at IS NULL RETURNING id",
            (user_id(x_user_id), body.throughId),
        )
        return ok({"throughId": body.throughId})

    return router
