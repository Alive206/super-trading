"""Session behaviour: streamed tokens, a persisted reply, and conversation management.

Contract:
- The analyst streams chunks as `token` run events, and the run finishes with `done`.
- A successful run writes one assistant message with the answer and run_id, in the same transaction
  as the succeeded status.
- A failed run writes no assistant message.
- PATCH renames a conversation for its owner only.
- DELETE removes a conversation for its owner only, and is refused with 409 while a run is active.
- GET messages reports activeRunId while a run is queued or running.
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
from langgraph.checkpoint.memory import MemorySaver

from agent.routers.runs import build_router
from agent.services import runner
from agent.store import runs
from shared.db import Pool, create_pool
from shared.http import install_handlers
from tests.react_fakes import standard_model
from tests.test_graph_behaviour import GOOD_ANSWER, TODAY, FakeIngest, _bars, _news
from tests.test_runner import FakeUser, _cfg

DSN = os.environ.get("ST_TEST_DSN", "")
pytestmark = pytest.mark.skipif(not DSN, reason="ST_TEST_DSN is not set")


@pytest.fixture(autouse=True)
def stable_research_date(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("agent.graph.rules.today_shanghai", lambda: TODAY)


if sys.platform == "win32":
    import asyncio

    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

USER_A = 980001
USER_B = 980002


class NoopStarter:
    def start(self, run: runs.RunRecord) -> None:
        return None


async def _wipe(pool: Pool) -> None:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "DELETE FROM trade_agent_conversation WHERE user_id IN (%s, %s)", (USER_A, USER_B)
        )


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[Pool]:
    p = create_pool(DSN, max_size=4)
    await p.open()
    await _wipe(p)
    try:
        yield p
    finally:
        await _wipe(p)
        await p.close()


@pytest_asyncio.fixture
async def app(pool: Pool) -> AsyncIterator[FastAPI]:
    application = FastAPI()
    install_handlers(application)
    application.include_router(build_router(pool, NoopStarter()))
    yield application


def _client(application: FastAPI, user_id: int | None) -> httpx.AsyncClient:
    headers = {} if user_id is None else {"X-User-Id": str(user_id)}
    transport = httpx.ASGITransport(app=application)
    return httpx.AsyncClient(transport=transport, base_url="http://t", headers=headers)


def _deps(pool: Pool, user: FakeUser, ingest: Any) -> runner.RunDeps:
    return runner.RunDeps(pool=pool, user=user, ingest=ingest, checkpointer=MemorySaver())  # type: ignore[arg-type]


async def _new_run(pool: Pool, user_id: int, tag: str) -> runs.RunRecord:
    conv = await runs.create_conversation(pool, user_id, "t")
    run, _ = await runs.create_run_with_message(
        pool,
        user_id=user_id,
        conversation_id=conv,
        client_request_id=f"sess-{tag}",
        question="600519 怎么看",
        symbols=["600519.SH"],
    )
    return run


async def test_successful_run_streams_tokens_then_done(
    pool: Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_llm = standard_model(responses=[GOOD_ANSWER])
    monkeypatch.setattr(runner, "build_chat_model", lambda cfg, model: fake_llm)
    ingest = FakeIngest(bars_result=_bars(118.0), news_result=_news(3), hot_result=[])
    run = await _new_run(pool, USER_A, "tok")

    await runner.execute(_deps(pool, FakeUser(_cfg()), ingest), run)

    events = await runs.events_after(pool, run.id, after_seq=0)
    tokens = [e.payload["text"] for e in events if e.event_type == "token"]
    assert tokens, "the analyst must emit token events"
    assert "".join(tokens) == GOOD_ANSWER
    assert len(tokens) < len(GOOD_ANSWER) / 10, "batch token deltas before database writes"
    assert events[-1].event_type == "done"


async def test_chart_is_streamed_before_feedback_and_final_answer_receives_receipt(
    pool: Pool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    fake_llm = standard_model(responses=[GOOD_ANSWER], technical=True)
    monkeypatch.setattr(runner, "build_chat_model", lambda cfg, model: fake_llm)
    ingest = FakeIngest(bars_result=_bars(118.0, days=70), news_result=_news(3), hot_result=[])
    run = await _new_run(pool, USER_A, "chart-feedback")
    await runs.append_event(pool, run.id, "chart_client", {"enabled": True})
    task = asyncio.create_task(runner.execute(_deps(pool, FakeUser(_cfg()), ingest), run))
    try:
        for _ in range(100):
            events = await runs.events_after(pool, run.id, 0)
            chart = next((e for e in events if e.event_type == "chart"), None)
            if chart is not None:
                await runs.acknowledge_chart(pool, run.id, chart.payload["id"], "rendered")
                break
            await asyncio.sleep(0.02)
        else:
            pytest.fail("chart must stream while research waits for feedback")
        await asyncio.wait_for(task, 5)
        result = await runs.get_run(pool, USER_A, run.id)
        assert result is not None and result.result is not None
        assert result.status == "succeeded"
        technical = [e for e in result.result["evidence"] if e["kind"] == "technical"]
        assert technical and "浏览器已渲染" in technical[0]["text"]
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def test_successful_run_persists_assistant_reply_with_run_id(
    pool: Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_llm = standard_model(responses=[GOOD_ANSWER])
    monkeypatch.setattr(runner, "build_chat_model", lambda cfg, model: fake_llm)
    ingest = FakeIngest(bars_result=_bars(118.0), news_result=_news(3), hot_result=[])
    run = await _new_run(pool, USER_A, "persist")

    await runner.execute(_deps(pool, FakeUser(_cfg()), ingest), run)

    messages = await runs.list_messages(pool, run.conversation_id, limit=50)
    assistant = [m for m in messages if m.role == "assistant"]
    assert len(assistant) == 1
    assert assistant[0].run_id == run.id
    assert assistant[0].content == GOOD_ANSWER


async def test_followup_receives_only_own_prior_complete_turn(
    pool: Pool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from agent.services.history import load_history

    model = standard_model(responses=[GOOD_ANSWER])
    monkeypatch.setattr(runner, "build_chat_model", lambda cfg, name: model)
    first = await _new_run(pool, USER_A, "history-context")
    await runner.execute(
        _deps(pool, FakeUser(_cfg()), FakeIngest(bars_result=_bars(118.0), news_result=_news(3))),
        first,
    )
    second, _ = await runs.create_run_with_message(
        pool,
        user_id=USER_A,
        conversation_id=first.conversation_id,
        client_request_id="history-followup",
        question="它的资金流如何",
        symbols=[],
    )
    history = await load_history(pool, second)
    assert len(history) == 2
    assert history[-1]["symbols"] == ["600519.SH"]
    assert all(item["content"] != second.question for item in history)
    from dataclasses import replace

    assert await load_history(pool, replace(second, user_id=USER_B)) == []


async def test_failed_run_writes_no_assistant_message(
    pool: Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(cfg: Any, model: str) -> None:
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(runner, "build_chat_model", boom)
    run = await _new_run(pool, USER_A, "fail")

    await runner.execute(_deps(pool, FakeUser(_cfg()), object()), run)

    messages = await runs.list_messages(pool, run.conversation_id, limit=50)
    assert [m.role for m in messages] == ["user"]


async def test_rename_is_owner_only(app: FastAPI, pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "old")
    async with _client(app, USER_B) as c:
        denied = await c.patch(f"/internal/agent/conversations/{conv}", json={"title": "hijack"})
    async with _client(app, USER_A) as c:
        ok_resp = await c.patch(f"/internal/agent/conversations/{conv}", json={"title": "new name"})

    assert denied.status_code == 404
    assert ok_resp.status_code == 200
    assert ok_resp.json()["data"]["title"] == "new name"


async def test_rename_rejects_blank_title(app: FastAPI, pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "old")
    async with _client(app, USER_A) as c:
        resp = await c.patch(f"/internal/agent/conversations/{conv}", json={"title": "   "})
    assert resp.status_code == 400
    record = await runs.get_conversation(pool, USER_A, conv)
    assert record is not None and record.title == "old"


async def test_delete_removes_conversation_and_its_messages(app: FastAPI, pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "gone")
    await runs.create_run_with_message(
        pool,
        user_id=USER_A,
        conversation_id=conv,
        client_request_id="d-1",
        question="q",
        symbols=[],
    )
    # Finish the run first: deleting a conversation with an active run is refused (see below).
    run = await runs.get_active_run(pool, conv)
    assert run is not None
    await runs.set_status(pool, run.id, "failed", error="测试", finished=True)

    async with _client(app, USER_A) as c:
        resp = await c.delete(f"/internal/agent/conversations/{conv}")
    assert resp.status_code == 200
    assert await runs.get_conversation(pool, USER_A, conv) is None
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT count(*) FROM trade_agent_message WHERE conversation_id = %s", (conv,)
        )
        row = await cur.fetchone()
    assert row is not None and row[0] == 0


async def test_delete_is_owner_only(app: FastAPI, pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "mine")
    async with _client(app, USER_B) as c:
        resp = await c.delete(f"/internal/agent/conversations/{conv}")
    assert resp.status_code == 404
    assert await runs.get_conversation(pool, USER_A, conv) is not None


async def test_delete_is_refused_while_a_run_is_active(app: FastAPI, pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "busy")
    await runs.create_run_with_message(
        pool,
        user_id=USER_A,
        conversation_id=conv,
        client_request_id="busy-1",
        question="q",
        symbols=[],
    )
    async with _client(app, USER_A) as c:
        resp = await c.delete(f"/internal/agent/conversations/{conv}")
    assert resp.status_code == 409
    assert await runs.get_conversation(pool, USER_A, conv) is not None


async def test_messages_report_active_run_until_it_finishes(
    app: FastAPI, pool: Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await _new_run(pool, USER_A, "active")
    async with _client(app, USER_A) as c:
        during = await c.get(f"/internal/agent/conversations/{run.conversation_id}/messages")
    assert during.json()["data"]["activeRunId"] == run.id

    fake_llm = standard_model(responses=[GOOD_ANSWER])
    monkeypatch.setattr(runner, "build_chat_model", lambda cfg, model: fake_llm)
    ingest = FakeIngest(bars_result=_bars(118.0), news_result=_news(3), hot_result=[])
    await runner.execute(_deps(pool, FakeUser(_cfg()), ingest), run)

    async with _client(app, USER_A) as c:
        after = await c.get(f"/internal/agent/conversations/{run.conversation_id}/messages")
    assert after.json()["data"]["activeRunId"] is None
    roles = [m["role"] for m in after.json()["data"]["items"]]
    assert roles == ["user", "assistant"]
