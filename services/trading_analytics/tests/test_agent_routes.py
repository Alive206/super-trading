"""Agent HTTP contract tests. They use a fake runner (so no model or network) and the real store.

Contract:
- POST /internal/agent/conversations/{id}/messages: 202 with runId for a new run; the same
  clientRequestId returns the existing runId with 200; an active run in the conversation gives 409;
  another user's conversation gives 404.
- GET /internal/agent/runs/{runId}: 200 for the owner only; 404 for anyone else.
- GET /internal/agent/runs/{runId}/events: SSE with id:<seq>; Last-Event-ID resumes after that seq.
- X-User-Id is required; a missing or malformed value gives 401.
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

from agent.routers import runs as runs_router
from agent.store import runs
from shared.db import Pool, create_pool

DSN = os.environ.get("ST_TEST_DSN", "")
pytestmark = pytest.mark.skipif(not DSN, reason="ST_TEST_DSN is not set")

if sys.platform == "win32":
    import asyncio

    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

USER_A = 940001
USER_B = 940002


class NoopRunner:
    """Accept a run and do nothing.

    The contract tests exercise HTTP and storage, not execution.
    """

    def __init__(self) -> None:
        self.started: list[int] = []

    def start(self, run: runs.RunRecord) -> None:
        self.started.append(run.id)


@pytest_asyncio.fixture
async def app_and_pool() -> AsyncIterator[tuple[FastAPI, Pool, NoopRunner]]:
    pool = create_pool(DSN, max_size=4)
    await pool.open()
    await _wipe(pool)
    app = FastAPI()
    noop = NoopRunner()
    app.include_router(runs_router.build_router(pool, noop))
    try:
        yield app, pool, noop
    finally:
        await _wipe(pool)
        await pool.close()


async def _wipe(pool: Pool) -> None:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "DELETE FROM trade_agent_conversation WHERE user_id IN (%s, %s)",
            (USER_A, USER_B),
        )


def _client(app: FastAPI, user_id: int | None) -> httpx.AsyncClient:
    headers = {} if user_id is None else {"X-User-Id": str(user_id)}
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://t", headers=headers)


async def _conversation(pool: Pool, user: int) -> int:
    return await runs.create_conversation(pool, user, "t")


def _body(client_request_id: str, question: str = "600519 怎么看") -> dict[str, Any]:
    return {"clientRequestId": client_request_id, "question": question, "symbols": ["600519.SH"]}


async def test_new_message_returns_202_with_run_id(app_and_pool: Any) -> None:
    app, pool, noop = app_and_pool
    conv = await _conversation(pool, USER_A)
    async with _client(app, USER_A) as c:
        resp = await c.post(f"/internal/agent/conversations/{conv}/messages", json=_body("r-1"))
    assert resp.status_code == 202
    data = resp.json()["data"]
    assert data["runId"] > 0
    assert data["status"] == "queued"
    assert noop.started == [data["runId"]]


async def test_replayed_request_returns_existing_run_without_restarting(
    app_and_pool: Any,
) -> None:
    app, pool, noop = app_and_pool
    conv = await _conversation(pool, USER_A)
    async with _client(app, USER_A) as c:
        first = await c.post(f"/internal/agent/conversations/{conv}/messages", json=_body("r-dup"))
        await runs.set_status(pool, first.json()["data"]["runId"], "succeeded", finished=True)
        second = await c.post(f"/internal/agent/conversations/{conv}/messages", json=_body("r-dup"))

    assert first.status_code == 202
    assert second.status_code == 200
    assert second.json()["data"]["runId"] == first.json()["data"]["runId"]
    assert len(noop.started) == 1, "a replayed request must not start a second run"


async def test_active_run_in_conversation_gives_409(app_and_pool: Any) -> None:
    app, pool, _ = app_and_pool
    conv = await _conversation(pool, USER_A)
    async with _client(app, USER_A) as c:
        first = await c.post(f"/internal/agent/conversations/{conv}/messages", json=_body("r-a"))
        assert first.status_code == 202
        busy = await c.post(f"/internal/agent/conversations/{conv}/messages", json=_body("r-b"))
    assert busy.status_code == 409


async def test_other_users_conversation_is_not_found(app_and_pool: Any) -> None:
    app, pool, noop = app_and_pool
    conv = await _conversation(pool, USER_A)
    async with _client(app, USER_B) as c:
        resp = await c.post(f"/internal/agent/conversations/{conv}/messages", json=_body("r-x"))
    assert resp.status_code == 404
    assert noop.started == [], "no run may start in someone else's conversation"


async def test_run_status_is_visible_only_to_owner(app_and_pool: Any) -> None:
    app, pool, _ = app_and_pool
    conv = await _conversation(pool, USER_A)
    async with _client(app, USER_A) as c:
        posted = await c.post(f"/internal/agent/conversations/{conv}/messages", json=_body("r-o"))
        run_id = posted.json()["data"]["runId"]
        own = await c.get(f"/internal/agent/runs/{run_id}")
    async with _client(app, USER_B) as c:
        other = await c.get(f"/internal/agent/runs/{run_id}")
    assert own.status_code == 200
    assert own.json()["data"]["status"] == "queued"
    assert own.json()["data"]["symbols"] == ["600519.SH"]
    assert other.status_code == 404


async def test_missing_user_header_is_unauthorized(app_and_pool: Any) -> None:
    app, pool, _ = app_and_pool
    conv = await _conversation(pool, USER_A)
    async with _client(app, None) as c:
        resp = await c.post(f"/internal/agent/conversations/{conv}/messages", json=_body("r-n"))
    assert resp.status_code == 401


async def test_malformed_user_header_is_unauthorized(app_and_pool: Any) -> None:
    app, pool, _ = app_and_pool
    conv = await _conversation(pool, USER_A)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t",
                                 headers={"X-User-Id": "not-a-number"}) as c:
        resp = await c.post(f"/internal/agent/conversations/{conv}/messages", json=_body("r-m"))
    assert resp.status_code == 401


async def test_events_stream_resumes_after_last_event_id(app_and_pool: Any) -> None:
    app, pool, _ = app_and_pool
    conv = await _conversation(pool, USER_A)
    run, _ = await runs.create_run_with_message(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="r-s",
        question="q", symbols=[],
    )
    for name in ("classify", "fetch"):
        await runs.append_event(pool, run.id, "node", {"node": name})
    await runs.append_event(pool, run.id, "done", {"confidence": "low"})
    # Production marks the run final before the stream is read. A still-open run would keep the
    # stream polling by design, so the test finishes the run to exercise the closing path.
    await runs.set_status(pool, run.id, "succeeded", finished=True)

    async with _client(app, USER_A) as c:
        resumed = await c.get(f"/internal/agent/runs/{run.id}/events",
                              headers={"Last-Event-ID": "1"})
    text = resumed.text
    assert resumed.status_code == 200
    assert resumed.headers["content-type"].startswith("text/event-stream")
    assert "id: 1\n" not in text, "events up to Last-Event-ID must not be replayed"
    assert "id: 2\n" in text and "id: 3\n" in text


async def test_events_stream_is_hidden_from_other_users(app_and_pool: Any) -> None:
    app, pool, _ = app_and_pool
    conv = await _conversation(pool, USER_A)
    run, _ = await runs.create_run_with_message(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="r-h",
        question="q", symbols=[],
    )
    async with _client(app, USER_B) as c:
        resp = await c.get(f"/internal/agent/runs/{run.id}/events")
    assert resp.status_code == 404


async def test_chart_receipts_are_owned_idempotent_and_sequence_safe(app_and_pool: Any) -> None:
    import asyncio

    app, pool, _ = app_and_pool
    conv = await _conversation(pool, USER_A)
    run, _ = await runs.create_run_with_message(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="chart-receipt",
        question="q", symbols=["600519.SH"],
    )
    chart_id = f"chart-{run.id}-1"
    artifact = {"id": chart_id, "symbol": "600519.SH", "series": [], "drawings": []}
    await runs.append_event(pool, run.id, "chart", artifact)
    path = f"/internal/agent/runs/{run.id}/charts/{chart_id}/result"
    async with _client(app, USER_B) as other:
        assert (await other.post(path, json={"status": "rendered"})).status_code == 404
    async with _client(app, USER_A) as owner:
        replies = await asyncio.gather(
            owner.post(path, json={"status": "rendered"}),
            owner.post(path, json={"status": "rendered"}),
            runs.append_event(pool, run.id, "node", {"node": "research"}),
        )
        assert replies[0].status_code == replies[1].status_code == 200
        assert (await owner.post(path, json={"status": "invented"})).status_code == 422
        unknown = path.replace(chart_id, "chart-unknown-1")
        assert (await owner.post(unknown, json={"status": "rendered"})).status_code == 404
        view = (await owner.get(f"/internal/agent/runs/{run.id}")).json()["data"]
        assert view["charts"] == [artifact]
    events = await runs.events_after(pool, run.id, 0)
    assert len([e for e in events if e.event_type == "chart_result"]) == 1
    assert [e.seq for e in events] == list(range(1, len(events)+1))
