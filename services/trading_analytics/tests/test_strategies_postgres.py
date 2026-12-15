"""Real PostgreSQL strategy lifecycle; no live model, market or SMTP calls."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from agent.routers.strategies import build_router
from agent.services.runner import RunDeps
from agent.store import strategies as store
from agent.strategies import mail
from agent.strategies.service import StrategyService
from shared.db import Pool, create_pool
from shared.http import AppError, install_handlers
from tests.test_strategy_rules import bars, definition

DSN = os.environ.get("ST_TEST_DSN", "")
pytestmark = pytest.mark.skipif(not DSN, reason="ST_TEST_DSN is not set")
USER = 967311


async def test_compilation_stream_persists_progress_and_ready_definition(
    pool: Pool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    from types import SimpleNamespace

    from langchain_core.messages import AIMessage

    from agent.strategies import service as service_module

    model = AsyncMock()
    model.ainvoke.side_effect = [
        AIMessage(content='{"queries":[]}'),
        AIMessage(content=json.dumps({"definition": definition(), "questions": []})),
    ]
    user = AsyncMock()
    user.effective_llm_config.return_value = SimpleNamespace(
        api_key="isolated-compile-secret", model_main="fake-model"
    )
    monkeypatch.setattr(service_module, "build_chat_model", lambda *args: model)
    draft = await store.create_draft(
        pool, USER, "stream-draft", "600519.SH上穿20日线且成交量超过前5日均值1.5倍"
    )
    ingest = AsyncMock()
    ingest.overview.return_value = {"items": [{"name": "沪深300"}]}
    ingest.bars.return_value = bars()
    await StrategyService(RunDeps(pool, user, ingest, None)).compile(draft)
    saved = await store.one(
        pool, "SELECT * FROM trade_agent_strategy_draft WHERE id=%s", (draft["id"],)
    )
    assert saved and saved["status"] == "ready"
    events = await store.many(
        pool,
        "SELECT payload FROM trade_agent_strategy_draft_event WHERE draft_id=%s",
        (draft["id"],),
    )
    assert any(row["payload"].get("node") == "compile_validate" for row in events)
    assert "isolated-compile-secret" not in repr(saved) + repr(events)


async def test_background_model_failure_keeps_rules_and_mail_failure_isolated(
    pool: Pool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dataclasses import replace

    from agent.strategies.rules import SHANGHAI
    from shared.settings import settings

    strategy = await create(pool)
    await store.one(
        pool,
        "UPDATE trade_agent_strategy SET email_enabled=true WHERE id=%s RETURNING id",
        (strategy["id"],),
    )
    execution = await store.enqueue(pool, USER, strategy["id"], "runner-test")
    user, ingest = AsyncMock(), AsyncMock()
    user.notification_contact.return_value = {
        "emailVerified": True,
        "emailVersion": 3,
        "email": "isolated@example.com",
    }
    user.effective_llm_config.side_effect = RuntimeError("model unavailable")
    ingest.calendar.return_value = {"state": "open", "latestTradingDate": "2026-12-02"}
    market_bars = bars()
    actual_day = (
        datetime.fromtimestamp(execution["scheduled_for"] / 1000, UTC).astimezone(SHANGHAI).date()
    )
    shift = actual_day - market_bars[-1].trade_date
    ingest.bars.return_value = [replace(b, trade_date=b.trade_date + shift) for b in market_bars]
    service = StrategyService(RunDeps(pool, user, ingest, None))
    try:
        await service.execute(execution)
        saved = await store.one(
            pool, "SELECT * FROM trade_agent_strategy_execution WHERE id=%s", (execution["id"],)
        )
        assert saved and saved["status"] == "limited"
        assert saved["result"]["outcome"] == "triggered"
        assert saved["result"]["items"][0]["value"] is True
        deliveries = await store.many(
            pool, "SELECT * FROM trade_agent_delivery WHERE user_id=%s", (USER,)
        )
        assert len(deliveries) == 1
        monkeypatch.setattr(settings, "smtp_host", "isolated.invalid")
        monkeypatch.setattr(settings, "smtp_from", "sender@example.com")
        monkeypatch.setattr(settings, "public_url", "https://example.com")

        def fail_send(*args: Any) -> None:
            raise RuntimeError("isolated SMTP failure")

        monkeypatch.setattr(mail, "send", fail_send)
        assert await mail.deliver_one(pool, user)
        delivery = await store.one(
            pool, "SELECT * FROM trade_agent_delivery WHERE id=%s", (deliveries[0]["id"],)
        )
        assert delivery and delivery["status"] == "pending" and delivery["attempts"] == 1
        user.notification_contact.return_value["emailVersion"] = 4
        await store.one(
            pool,
            "UPDATE trade_agent_delivery SET next_attempt_at=now() WHERE id=%s RETURNING id",
            (delivery["id"],),
        )
        assert await mail.deliver_one(pool, user)
        cancelled = await store.one(
            pool, "SELECT status FROM trade_agent_delivery WHERE id=%s", (delivery["id"],)
        )
        assert cancelled and cancelled["status"] == "cancelled"
    finally:
        await store.many(
            pool, "DELETE FROM trade_agent_conversation WHERE user_id=%s RETURNING id", (USER,)
        )


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[Pool]:
    pool = create_pool(DSN, max_size=4)
    await pool.open()

    async def wipe() -> None:
        async with pool.connection() as conn, conn.cursor() as cur:
            for table in [
                "trade_agent_delivery",
                "trade_agent_notification",
                "trade_agent_strategy_execution",
                "trade_agent_strategy_revision",
                "trade_agent_strategy",
                "trade_agent_strategy_draft",
            ]:
                if table.endswith("revision"):
                    await cur.execute(
                        "DELETE FROM trade_agent_strategy_revision WHERE strategy_id IN "
                        "(SELECT id FROM trade_agent_strategy WHERE user_id=%s)",
                        (USER,),
                    )
                else:
                    await cur.execute(f"DELETE FROM {table} WHERE user_id=%s", (USER,))

    await wipe()
    try:
        yield pool
    finally:
        await wipe()
        await pool.close()


async def create(pool: Pool) -> dict[str, Any]:
    draft = await store.create_draft(pool, USER, "draft-test", "观察600519.SH的量价条件")
    await store.finish_draft(pool, draft["id"], {"status": "ready", "definition": definition()})
    return await store.create_strategy(
        pool,
        USER,
        {
            "clientRequestId": "strategy-test",
            "draftId": draft["id"],
            "status": "enabled",
            "scheduleTime": "16:00",
            "tradingDaysOnly": True,
            "emailEnabled": False,
            "notifyMode": "always",
        },
    )


async def test_revision_manual_idempotency_conflict_and_atomic_notice(pool: Pool) -> None:
    strategy = await create(pool)
    sid = strategy["id"]
    executions = await asyncio.gather(
        *[store.enqueue(pool, USER, sid, "manual-test") for _ in range(4)]
    )
    assert len({row["id"] for row in executions}) == 1
    with pytest.raises(AppError) as conflict:
        await store.enqueue(pool, USER, sid, "manual-other")
    assert conflict.value.http_status == 409
    await store.update_strategy(pool, USER, sid, {"expectedVersion": 1, "status": "paused"})
    with pytest.raises(AppError):
        await store.update_strategy(pool, USER, sid, {"expectedVersion": 1, "status": "enabled"})
    claimed = await store.claim_execution(pool)
    assert claimed and claimed["version"] == 1
    await store.finish_execution(
        pool, claimed["id"], "succeeded", {"summary": "条件满足", "outcome": "triggered"}
    )
    await store.finish_execution(pool, claimed["id"], "failed", {}, "重复完成")
    notices = await store.many(
        pool, "SELECT * FROM trade_agent_notification WHERE user_id=%s", (USER,)
    )
    assert len(notices) == 1 and notices[0]["summary"] == "条件满足"
    assert (await store.strategy(pool, USER, sid))["version"] == 2


async def test_scheduler_claims_once_and_marks_missed_without_catchup_storm(pool: Pool) -> None:
    strategy = await create(pool)
    now = datetime.now(UTC)
    await store.one(
        pool,
        "UPDATE trade_agent_strategy SET next_run_at=%s WHERE id=%s RETURNING id",
        (now - timedelta(minutes=1), strategy["id"]),
    )
    await asyncio.gather(store.schedule_due(pool, now), store.schedule_due(pool, now))
    rows = await store.many(
        pool, "SELECT * FROM trade_agent_strategy_execution WHERE user_id=%s", (USER,)
    )
    assert len(rows) == 1 and rows[0]["status"] == "queued"
    await store.finish_execution(pool, rows[0]["id"], "succeeded", {"summary": "完成"})
    await store.one(
        pool,
        "UPDATE trade_agent_strategy SET next_run_at=%s WHERE id=%s RETURNING id",
        (now - timedelta(days=3), strategy["id"]),
    )
    await store.schedule_due(pool, now)
    rows = await store.many(
        pool, "SELECT status FROM trade_agent_strategy_execution WHERE user_id=%s", (USER,)
    )
    assert len(rows) == 2 and any(row["status"] == "missed" for row in rows)


async def test_routes_isolate_users_replay_drafts_and_read_only_visible_messages(
    pool: Pool,
) -> None:
    strategy = await create(pool)
    app = FastAPI()
    install_handlers(app)
    app.include_router(build_router(pool, AsyncMock()))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test", headers={"X-User-Id": str(USER)}
    ) as client:
        response = await client.get("/internal/agent/strategies")
        assert response.status_code == 200
        assert response.json()["data"]["items"][0]["id"] == strategy["id"]
        assert (
            await client.get(
                f"/internal/agent/strategies/{strategy['id']}", headers={"X-User-Id": str(USER + 1)}
            )
        ).status_code == 404
        body = {"clientRequestId": "api-draft", "prompt": "观察600519.SH放量"}
        first = await client.post("/internal/agent/strategy-drafts", json=body)
        second = await client.post("/internal/agent/strategy-drafts", json=body)
        assert first.status_code == 202
        assert first.json()["data"]["jobId"] == second.json()["data"]["jobId"]
        execution = await store.enqueue(pool, USER, strategy["id"], "notice-test")
        await store.finish_execution(pool, execution["id"], "succeeded", {"summary": "条件满足"})
        response = (await client.get("/internal/agent/notifications")).json()["data"]
        notice = response["items"][0]
        assert response["unreadCount"] == 1
        assert (
            await client.patch(
                f"/internal/agent/notifications/{notice['id']}",
                headers={"X-User-Id": str(USER + 1)},
            )
        ).status_code == 404
        await client.post(
            "/internal/agent/notifications/read-all", json={"throughId": notice["id"] - 1}
        )
        assert (await client.get("/internal/agent/notifications")).json()["data"][
            "unreadCount"
        ] == 1
        await client.patch(f"/internal/agent/notifications/{notice['id']}")
        assert (await client.get("/internal/agent/notifications")).json()["data"][
            "unreadCount"
        ] == 0
