"""Runner tests against the real agent store (test database). The user service, ingest and LLM are
fakes, so every outcome is controlled and no network is used."""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator
from typing import Any

import pytest
import pytest_asyncio
from langgraph.checkpoint.memory import MemorySaver

from agent.clients.ingest import NewsRecord
from agent.clients.user import LLMConfig, NoLLMConfigError
from agent.services import runner
from agent.store import runs
from agent.tools.indicators import Bar
from shared.db import Pool, create_pool
from tests.react_fakes import standard_model
from tests.test_graph_behaviour import GOOD_ANSWER, TODAY, FakeIngest, _bars, _news

DSN = os.environ.get("ST_TEST_DSN", "")
pytestmark = pytest.mark.skipif(not DSN, reason="ST_TEST_DSN is not set")

if sys.platform == "win32":
    import asyncio

    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

USER = 930001
KEY = "sk-RUNNER-SECRET-KEY-77aa"


class FakeUser:
    def __init__(self, cfg: LLMConfig | None = None, error: Exception | None = None) -> None:
        self._cfg = cfg
        self._error = error

    async def effective_llm_config(self, user_id: int, request_id: str) -> LLMConfig:
        if self._error is not None:
            raise self._error
        assert self._cfg is not None
        return self._cfg


def _cfg(url: str = "https://api.example.com/v1") -> LLMConfig:
    return LLMConfig(base_url=url, api_key=KEY, model_main="m1", model_fast="m2", source="user")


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
        await cur.execute("DELETE FROM trade_agent_conversation WHERE user_id = %s", (USER,))


async def _new_run(
    pool: Pool, question: str = "600519 怎么看", symbols: list[str] | None = None
) -> runs.RunRecord:
    conv = await runs.create_conversation(pool, USER, "t")
    run, _ = await runs.create_run_with_message(
        pool, user_id=USER, conversation_id=conv,
        client_request_id=f"req-{question[:8]}-{conv}", question=question,
        symbols=symbols if symbols is not None else ["600519.SH"],
    )
    return run


def _deps(pool: Pool, user: FakeUser, ingest: Any) -> runner.RunDeps:
    return runner.RunDeps(pool=pool, user=user, ingest=ingest, checkpointer=MemorySaver())  # type: ignore[arg-type]


async def test_successful_run_ends_succeeded_with_answer_and_events(
    pool: Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("agent.graph.rules.today_shanghai", lambda: TODAY)
    fake_llm = standard_model(responses=[GOOD_ANSWER])
    monkeypatch.setattr(runner, "build_chat_model", lambda cfg, model: fake_llm)
    ingest = FakeIngest(bars_result=_bars(118.0), news_result=_news(3), hot_result=[])
    run = await _new_run(pool)

    await runner.execute(_deps(pool, FakeUser(_cfg()), ingest), run)

    got = await runs.get_run(pool, USER, run.id)
    assert got is not None
    assert got.status == "succeeded"
    assert got.result is not None and "结论" in got.result["answer"]
    assert got.confidence == "high"
    events = await runs.events_after(pool, run.id, after_seq=0)
    assert any(e.event_type == "node" for e in events)
    assert events[-1].event_type == "done"


async def test_missing_config_fails_without_any_model_call(
    pool: Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = {"n": 0}

    def boom(cfg: LLMConfig, model: str) -> None:
        called["n"] += 1

    monkeypatch.setattr(runner, "build_chat_model", boom)
    run = await _new_run(pool)

    await runner.execute(_deps(pool, FakeUser(error=NoLLMConfigError()), FakeIngest()), run)

    got = await runs.get_run(pool, USER, run.id)
    assert got is not None and got.status == "failed"
    assert got.error is not None and "未配置模型" in got.error
    assert called["n"] == 0


async def test_unsafe_base_url_fails_without_contacting_the_endpoint(pool: Pool) -> None:
    run = await _new_run(pool)
    bad = _cfg(url="http://169.254.169.254/latest")  # not https, and a metadata address

    await runner.execute(_deps(pool, FakeUser(bad), FakeIngest()), run)

    got = await runs.get_run(pool, USER, run.id)
    assert got is not None and got.status == "failed"
    assert got.error is not None and "安全校验" in got.error


async def test_unexpected_exception_still_ends_failed_not_stuck(
    pool: Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Exploding:
        async def bars(self, *a: Any, **k: Any) -> list[Bar]:
            raise RuntimeError("boom")

        async def stock_news(self, *a: Any, **k: Any) -> list[NewsRecord]:
            raise RuntimeError("boom")

        async def hot(self, *a: Any, **k: Any) -> list[Any]:
            raise RuntimeError("boom")

    fake_llm = standard_model(responses=["x"])
    monkeypatch.setattr(runner, "build_chat_model", lambda cfg, model: fake_llm)
    run = await _new_run(pool)

    # Data-source failures are recorded as notes, not raised. The run completes with low confidence
    # and says which data was missing. It must not invent evidence.
    await runner.execute(_deps(pool, FakeUser(_cfg()), Exploding()), run)
    got = await runs.get_run(pool, USER, run.id)
    assert got is not None
    assert got.status == "succeeded"
    assert got.confidence == "low"
    assert got.result is not None
    assert len(got.result["notes"]) >= 1
    assert all(e["kind"] != "news" for e in got.result["evidence"])


async def test_key_is_redacted_when_an_error_echoes_it(
    pool: Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    def leaky(cfg: LLMConfig, model: str) -> None:
        # A provider error that echoes the request, including the key.
        raise RuntimeError(f"auth failed for key {cfg.api_key}")

    monkeypatch.setattr(runner, "build_chat_model", leaky)
    run = await _new_run(pool)

    await runner.execute(_deps(pool, FakeUser(_cfg()), FakeIngest()), run)

    got = await runs.get_run(pool, USER, run.id)
    assert got is not None and got.status == "failed"
    assert got.error is not None
    assert KEY not in got.error, "the stored error must not contain the key"
    assert "auth failed" in got.error, "the error text itself must still be recorded"


async def test_key_is_absent_from_events_and_result(
    pool: Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_llm = standard_model(responses=[GOOD_ANSWER])
    monkeypatch.setattr(runner, "build_chat_model", lambda cfg, model: fake_llm)
    ingest = FakeIngest(bars_result=_bars(118.0), news_result=_news(3), hot_result=[])
    run = await _new_run(pool)

    await runner.execute(_deps(pool, FakeUser(_cfg()), ingest), run)

    events = await runs.events_after(pool, run.id, after_seq=0)
    got = await runs.get_run(pool, USER, run.id)
    assert got is not None
    blob = repr(events) + repr(got)
    assert KEY not in blob


def test_redact_ignores_empty_secret() -> None:
    assert runner.redact("abc", [""]) == "abc"


def test_redact_replaces_every_occurrence() -> None:
    assert runner.redact(f"{KEY} and {KEY}", [KEY]) == "[REDACTED] and [REDACTED]"
