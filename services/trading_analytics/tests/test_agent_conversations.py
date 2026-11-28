"""Conversation contract tests. Real store, no model: create, list and read message history.

Contract:
- POST /internal/agent/conversations: 201 with the new conversation; title is optional and capped.
- GET /internal/agent/conversations: only the caller's conversations, newest first, capped by limit.
- GET /internal/agent/conversations/{id}/messages: the owner's messages, oldest first; 404 for
others.
- X-User-Id is required; a missing or non-numeric value gives 401.
"""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from agent.routers.runs import build_router
from agent.store import runs
from shared.db import Pool, create_pool
from shared.http import install_handlers

DSN = os.environ.get("ST_TEST_DSN", "")
pytestmark = pytest.mark.skipif(not DSN, reason="ST_TEST_DSN is not set")

if sys.platform == "win32":
    import asyncio

    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

USER_A = 970001
USER_B = 970002


class NoopStarter:
    def start(self, run: runs.RunRecord) -> None:
        return None


@pytest_asyncio.fixture
async def app_and_pool() -> AsyncIterator[tuple[FastAPI, Pool]]:
    pool = create_pool(DSN, max_size=4)
    await pool.open()
    await _wipe(pool)
    app = FastAPI()
    # Same error handling as agent/main.py, so tests see the production response shape.
    install_handlers(app)
    app.include_router(build_router(pool, NoopStarter()))
    try:
        yield app, pool
    finally:
        await _wipe(pool)
        await pool.close()


async def _wipe(pool: Pool) -> None:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "DELETE FROM trade_agent_conversation WHERE user_id IN (%s, %s)", (USER_A, USER_B)
        )


def _client(app: FastAPI, user_id: int | None) -> httpx.AsyncClient:
    headers = {} if user_id is None else {"X-User-Id": str(user_id)}
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://t", headers=headers)


async def test_create_conversation_returns_201_with_id(app_and_pool: Any) -> None:
    app, _ = app_and_pool
    async with _client(app, USER_A) as c:
        resp = await c.post("/internal/agent/conversations", json={"title": "茅台分析"})
    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["id"] > 0
    assert data["title"] == "茅台分析"


async def test_create_conversation_without_title_uses_default(app_and_pool: Any) -> None:
    app, _ = app_and_pool
    async with _client(app, USER_A) as c:
        resp = await c.post("/internal/agent/conversations", json={})
    assert resp.status_code == 201
    assert resp.json()["data"]["title"] == "新对话"


async def test_create_conversation_rejects_overlong_title(app_and_pool: Any) -> None:
    app, _ = app_and_pool
    async with _client(app, USER_A) as c:
        resp = await c.post("/internal/agent/conversations", json={"title": "x" * 101})
    assert resp.status_code == 400
    assert resp.json()["code"] == 40000
    assert resp.json()["data"] is None


async def test_list_returns_only_own_conversations_newest_first(app_and_pool: Any) -> None:
    app, pool = app_and_pool
    first = await runs.create_conversation(pool, USER_A, "first")
    second = await runs.create_conversation(pool, USER_A, "second")
    await runs.create_conversation(pool, USER_B, "not mine")

    async with _client(app, USER_A) as c:
        resp = await c.get("/internal/agent/conversations")
    items = resp.json()["data"]["items"]
    ids = [i["id"] for i in items]
    assert resp.status_code == 200
    assert all(i["title"] != "not mine" for i in items)
    assert ids.index(second) < ids.index(first)


async def test_messages_are_visible_to_owner_only(app_and_pool: Any) -> None:
    app, pool = app_and_pool
    conv = await runs.create_conversation(pool, USER_A, "mine")
    await runs.create_run_with_message(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="m-1",
        question="600519 怎么看", symbols=["600519.SH"],
    )

    async with _client(app, USER_A) as c:
        own = await c.get(f"/internal/agent/conversations/{conv}/messages")
    async with _client(app, USER_B) as c:
        other = await c.get(f"/internal/agent/conversations/{conv}/messages")

    assert own.status_code == 200
    assert [m["content"] for m in own.json()["data"]["items"]] == ["600519 怎么看"]
    assert other.status_code == 404


async def test_missing_user_header_is_unauthorized(app_and_pool: Any) -> None:
    app, _ = app_and_pool
    async with _client(app, None) as c:
        resp = await c.get("/internal/agent/conversations")
    assert resp.status_code == 401
