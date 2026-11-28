"""Agent store tests against the real PostgreSQL test database (ST_TEST_DSN).

Each test uses its own user_id range and deletes what it created, so runs can be repeated.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio

from agent.store import runs
from shared.db import Pool, create_pool

DSN = os.environ.get("ST_TEST_DSN", "")
pytestmark = pytest.mark.skipif(not DSN, reason="ST_TEST_DSN is not set")

USER_A = 910001
USER_B = 910002


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[Pool]:
    p = create_pool(DSN, max_size=4)
    await p.open()
    try:
        await _wipe(p)
        yield p
    finally:
        await _wipe(p)
        await p.close()


async def _wipe(pool: Pool) -> None:
    async with pool.connection() as conn, conn.cursor() as cur:
        # 删除会话会级联删除其下的 run、message 与 run_event。随后再删一次 run，覆盖无会话的残留。
        await cur.execute(
            "DELETE FROM trade_agent_conversation WHERE user_id IN (%s, %s)", (USER_A, USER_B)
        )
        await cur.execute("DELETE FROM trade_agent_run WHERE user_id IN (%s, %s)", (USER_A, USER_B))


async def test_same_client_request_returns_existing_run(pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "t")
    first, created1 = await runs.create_run(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="req-1",
        question="q", symbols=["600519.SH"],
    )
    await runs.set_status(pool, first.id, "succeeded", finished=True)

    second, created2 = await runs.create_run(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="req-1",
        question="q", symbols=["600519.SH"],
    )

    assert created1 is True
    assert created2 is False
    assert second.id == first.id


async def test_second_active_run_in_same_conversation_is_rejected(pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "t")
    await runs.create_run(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="req-a",
        question="q1", symbols=[],
    )
    with pytest.raises(runs.ActiveRunConflictError):
        await runs.create_run(
            pool, user_id=USER_A, conversation_id=conv, client_request_id="req-b",
            question="q2", symbols=[],
        )


async def test_slot_frees_after_run_finishes(pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "t")
    first, _ = await runs.create_run(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="req-a",
        question="q1", symbols=[],
    )
    await runs.set_status(pool, first.id, "failed", error="boom", finished=True)

    second, created = await runs.create_run(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="req-b",
        question="q2", symbols=[],
    )
    assert created is True
    assert second.id != first.id


async def test_other_users_run_is_invisible(pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "t")
    run, _ = await runs.create_run(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="req-a",
        question="q", symbols=[],
    )
    assert await runs.get_run(pool, USER_B, run.id) is None
    assert await runs.get_run(pool, USER_A, run.id) is not None


async def test_events_are_sequenced_and_resumable(pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "t")
    run, _ = await runs.create_run(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="req-a",
        question="q", symbols=[],
    )
    seqs = [
        await runs.append_event(pool, run.id, "node", {"name": "classify"}),
        await runs.append_event(pool, run.id, "node", {"name": "fetch"}),
        await runs.append_event(pool, run.id, "done", {"ok": True}),
    ]
    assert seqs == [1, 2, 3]

    resumed = await runs.events_after(pool, run.id, after_seq=1)
    assert [e.seq for e in resumed] == [2, 3]
    assert resumed[-1].payload == {"ok": True}


async def test_stale_runs_are_interrupted_on_restart(pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "t")
    run, _ = await runs.create_run(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="req-a",
        question="q", symbols=[],
    )
    await runs.set_status(pool, run.id, "running")

    await runs.interrupt_stale_runs(pool)

    got = await runs.get_run(pool, USER_A, run.id)
    assert got is not None
    assert got.status == "interrupted"
    assert got.finished_at is not None


async def test_create_run_with_message_writes_message_once(pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "t")
    run, created = await runs.create_run_with_message(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="req-m1",
        question="600519 怎么看", symbols=["600519.SH"],
    )
    replay, created2 = await runs.create_run_with_message(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="req-m1",
        question="600519 怎么看", symbols=["600519.SH"],
    )

    assert created is True
    assert created2 is False
    assert replay.id == run.id

    messages = await runs.list_messages(pool, conv, limit=50)
    user_messages = [m for m in messages if m.role == "user"]
    assert len(user_messages) == 1, "a replayed request must not write a second question"
    assert user_messages[0].run_id == run.id


async def test_create_run_with_message_conflict_writes_no_message(pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "t")
    await runs.create_run_with_message(
        pool, user_id=USER_A, conversation_id=conv, client_request_id="req-c1",
        question="first", symbols=[],
    )
    with pytest.raises(runs.ActiveRunConflictError):
        await runs.create_run_with_message(
            pool, user_id=USER_A, conversation_id=conv, client_request_id="req-c2",
            question="second", symbols=[],
        )

    messages = await runs.list_messages(pool, conv, limit=50)
    assert [m.content for m in messages] == ["first"], "a rejected request must leave no message"


async def test_get_conversation_hides_other_users(pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "t")
    assert await runs.get_conversation(pool, USER_A, conv) is not None
    assert await runs.get_conversation(pool, USER_B, conv) is None


async def test_list_messages_returns_latest_in_order(pool: Pool) -> None:
    conv = await runs.create_conversation(pool, USER_A, "t")
    for i in range(3):
        run, _ = await runs.create_run_with_message(
            pool, user_id=USER_A, conversation_id=conv, client_request_id=f"req-o{i}",
            question=f"q{i}", symbols=[],
        )
        # Finish each run so the single active slot is free for the next question.
        await runs.set_status(pool, run.id, "succeeded", finished=True)

    last_two = await runs.list_messages(pool, conv, limit=2)
    assert [m.content for m in last_two] == ["q1", "q2"]
