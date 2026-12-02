"""End-to-end secret check.

Run the real graph with the real Postgres checkpointer, then search every
table in the test database for the API key marker. The marker must not appear anywhere.

Skipped unless ST_TEST_DSN is set. It writes only to the test database.
"""

from __future__ import annotations

import asyncio
import os
import sys
from uuid import uuid4

import psycopg
import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from agent.graph.nodes import build_graph
from agent.graph.runtime import RunContext
from tests.react_fakes import standard_model
from tests.test_graph_behaviour import GOOD_ANSWER, TODAY, FakeIngest, _bars, _news

DSN = os.environ.get("ST_TEST_DSN", "")
pytestmark = pytest.mark.skipif(not DSN, reason="ST_TEST_DSN is not set")

# psycopg async needs the Selector loop on Windows. shared/db.py sets this for the service; the
# test must set it too, because asyncio.run creates its own loop.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

MARKER = "sk-PG-SECRET-MARKER-5c1e7a"


async def _run_with_postgres(thread: str) -> dict[str, object]:
    llm = standard_model(responses=[GOOD_ANSWER], api_key=MARKER)
    ingest = FakeIngest(bars_result=_bars(118.0), news_result=_news(3), hot_result=[])
    async with AsyncPostgresSaver.from_conn_string(DSN) as saver:
        await saver.setup()
        graph = build_graph(saver)
        config = {"configurable": {"thread_id": thread}}
        result = await graph.ainvoke(
            {"question": "600519 research", "symbols": ["600519.SH"]}, config,
            context=RunContext(llm, ingest, "e2e", today=TODAY),
        )
        return dict(result)


def _dump_all(dsn: str) -> str:
    """Every row of every public table, as text, plus every bytea column's raw bytes as text.

    Row text renders bytea as a hex escape, so a text search alone cannot see a plaintext stored in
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


def test_api_key_is_absent_from_every_table_after_a_real_run() -> None:
    thread = f"secret-check-thread-{uuid4()}"
    asyncio.run(_run_with_postgres(thread))

    dump = _dump_all(DSN)

    assert MARKER not in dump, "API key leaked into the database"


def test_chart_feedback_callback_and_model_secret_do_not_enter_postgres() -> None:
    async def run() -> None:
        async def feedback(chart_id: str) -> str:
            return "浏览器已渲染"
        async with AsyncPostgresSaver.from_conn_string(DSN) as saver:
            await saver.setup()
            graph = build_graph(saver)
            config = {"configurable": {"thread_id": f"chart-feedback-postgres-{uuid4()}"}}
            result = await graph.ainvoke(
                {"question": "趋势回撤", "symbols": ["600519.SH"]}, config,
                context=RunContext(
                    standard_model([GOOD_ANSWER], technical=True, api_key=MARKER),
                    FakeIngest(bars_result=_bars(118.0, 70), news_result=_news(3)),
                    "pg-chart", today=TODAY, chart_feedback=feedback,
                ),
            )
            assert result["chart_ids"]
            assert any("浏览器已渲染" in e["text"] for e in result["evidence"])
            assert "'points':" not in repr(result)
    asyncio.run(run())
    assert MARKER not in _dump_all(DSN)
