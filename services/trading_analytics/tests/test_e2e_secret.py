"""Successful run through the real Postgres checkpointer, with the key searched in every table.

The HTTP wire path to a model provider is out of scope here: SSRF rules forbid loopback, and no real
provider key is available. The model object is built with a known key, so the test checks what the
production code controls: the graph, the checkpointer, events, results and every stored row.

Skipped unless ST_TEST_DSN is set. It writes only to the test database.
"""

from __future__ import annotations

import asyncio
import os
import sys
from typing import Any

import psycopg
import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from agent.clients.user import LLMConfig
from agent.services import runner
from agent.store import runs
from shared.db import create_pool
from tests.test_graph_behaviour import GOOD_ANSWER, FakeIngest, _bars, _news

DSN = os.environ.get("ST_TEST_DSN", "")
pytestmark = pytest.mark.skipif(not DSN, reason="ST_TEST_DSN is not set")

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

USER = 960001
KEY = "sk-E2E-SECRET-MARKER-2d9f4b"


class FakeUser:
    async def effective_llm_config(self, user_id: int, request_id: str) -> LLMConfig:
        return LLMConfig(base_url="https://api.example.com/v1", api_key=KEY,
                         model_main="m1", model_fast="m2", source="user")


def _dump_all(dsn: str) -> str:
    """Every row of every public table, as text, plus every bytea column's raw bytes as text.

    Row text renders bytea as a hex escape, so a text search alone cannot see a plaintext
        stored in a
    bytea column. This function reads each bytea column's bytes directly and appends them as latin-1
    text, so a substring search over the result covers both forms.
    """
    parts: list[str] = []
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'public' ORDER BY table_name, ordinal_position"
        )
        columns = cur.fetchall()
        tables = sorted({r[0] for r in columns})
        for table in tables:
            cur.execute(f'SELECT t::text FROM "{table}" t')  # noqa: S608
            parts.extend(str(r[0]) for r in cur.fetchall())
        for table, column, dtype in columns:
            if dtype != "bytea":
                continue
            # Identifiers come from the catalog, never from input.
            cur.execute(f'SELECT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL')  # noqa: S608
            for (blob,) in cur.fetchall():
                parts.append(bytes(blob).decode("latin-1"))
    return "\n".join(parts)


async def _run_once(monkeypatch: pytest.MonkeyPatch) -> tuple[runs.RunRecord, str]:
    # The fake model stands in for ChatOpenAI. monkeypatch restores the original on teardown.
    fake_llm: Any = FakeListChatModel(responses=[GOOD_ANSWER])
    monkeypatch.setattr(runner, "build_chat_model", lambda cfg, model: fake_llm)
    pool = create_pool(DSN, max_size=4)
    await pool.open()
    try:
        async with pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("DELETE FROM trade_agent_conversation WHERE user_id = %s", (USER,))
        async with AsyncPostgresSaver.from_conn_string(DSN) as saver:
            await saver.setup()
            conv = await runs.create_conversation(pool, USER, "e2e")
            run, _ = await runs.create_run_with_message(
                pool, user_id=USER, conversation_id=conv,
                client_request_id="e2e-1", question="600519 怎么看", symbols=["600519.SH"],
            )
            # The model is built with the key inside its client; the run config carries only the
            # model object, never the key string.
            deps = runner.RunDeps(
                pool=pool,
                user=FakeUser(),  # type: ignore[arg-type]
                ingest=FakeIngest(bars_result=_bars(118.0), news_result=_news(3),
                                  hot_result=[]),  # type: ignore[arg-type]
                checkpointer=saver,
            )
            await runner.execute(deps, run)
        got = await runs.get_run(pool, USER, run.id)
        assert got is not None
        # Dump now, while the run rows still exist. Cleanup below deletes them through the cascade,
        # so a dump taken after cleanup cannot see a leak in a run row.
        dump = _dump_all(DSN)
        return got, dump
    finally:
        async with pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("DELETE FROM trade_agent_conversation WHERE user_id = %s", (USER,))
        await pool.close()


def test_successful_run_writes_no_key_to_any_table(monkeypatch: pytest.MonkeyPatch) -> None:
    got, dump = asyncio.run(_run_once(monkeypatch))

    assert got.status == "succeeded", f"run ended {got.status}: {got.error}"
    assert got.result is not None and "结论" in got.result["answer"]

    assert KEY not in dump, "the API key was written to the database"
