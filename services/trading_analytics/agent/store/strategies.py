from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from agent.store import runs
from agent.strategies.rules import next_due
from shared.db import Connectable
from shared.http import AppError


def view(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: int(value.timestamp() * 1000) if isinstance(value, datetime) else value
        for key, value in row.items()
    }


async def one(pool: Connectable, sql: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(sql, params)
        row = await cur.fetchone()
        return view(row) if row else None


async def many(pool: Connectable, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(sql, params)
        return [view(row) for row in await cur.fetchall()]


async def create_draft(pool: Connectable, user: int, request: str, prompt: str) -> dict[str, Any]:
    row = await one(
        pool,
        "INSERT INTO trade_agent_strategy_draft "
        "(user_id,client_request_id,prompt) VALUES(%s,%s,%s) "
        "ON CONFLICT(user_id,client_request_id) DO UPDATE SET "
        "client_request_id=EXCLUDED.client_request_id RETURNING *",
        (user, request, prompt),
    )
    assert row
    return row


async def draft_event(pool: Connectable, draft_id: int, payload: dict[str, Any]) -> None:
    async with pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
        await cur.execute(
            "SELECT id FROM trade_agent_strategy_draft WHERE id=%s FOR UPDATE", (draft_id,)
        )
        await cur.execute(
            "INSERT INTO trade_agent_strategy_draft_event(draft_id,seq,payload) "
            "VALUES(%s,(SELECT COALESCE(max(seq),0)+1 FROM "
            "trade_agent_strategy_draft_event WHERE draft_id=%s),%s)",
            (draft_id, draft_id, Jsonb(payload)),
        )


async def finish_draft(pool: Connectable, draft_id: int, result: dict[str, Any]) -> None:
    await one(
        pool,
        "UPDATE trade_agent_strategy_draft SET status=%s,result=%s WHERE id=%s RETURNING id",
        (result["status"], Jsonb(result), draft_id),
    )
    await draft_event(pool, draft_id, {"status": result["status"]})


async def strategy(pool: Connectable, user: int, sid: int) -> dict[str, Any]:
    row = await one(
        pool,
        "SELECT s.*,r.prompt,r.definition FROM trade_agent_strategy s "
        "JOIN trade_agent_strategy_revision r ON r.strategy_id=s.id AND r.version=s.version "
        "WHERE s.user_id=%s AND s.id=%s",
        (user, sid),
    )
    if not row:
        raise AppError(404, 40400, "策略不存在")
    return row


async def create_strategy(pool: Connectable, user: int, data: dict[str, Any]) -> dict[str, Any]:
    async with (
        pool.connection() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT * FROM trade_agent_strategy WHERE user_id=%s AND client_request_id=%s",
            (user, data["clientRequestId"]),
        )
        existing = await cur.fetchone()
        if existing:
            return view(existing)
        await cur.execute(
            "SELECT * FROM trade_agent_strategy_draft WHERE id=%s AND user_id=%s "
            "AND status='ready'",
            (data["draftId"], user),
        )
        draft = await cur.fetchone()
        if not draft:
            raise AppError(400, 40000, "请先生成并校验策略")
        # Serialize creation on the draft: concurrent retries get the same strategy.
        await cur.execute(
            "SELECT id FROM trade_agent_strategy_draft WHERE id=%s FOR UPDATE", (draft["id"],)
        )
        await cur.execute(
            "INSERT INTO trade_agent_strategy(user_id,client_request_id,name,status,"
            "schedule_time,trading_days_only,email_enabled,notify_mode,next_run_at) "
            "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) "
            "ON CONFLICT(user_id,client_request_id) DO NOTHING RETURNING *",
            (
                user,
                data["clientRequestId"],
                draft["result"]["definition"]["name"],
                data["status"],
                data["scheduleTime"],
                data["tradingDaysOnly"],
                data["emailEnabled"],
                data["notifyMode"],
                next_due(data["scheduleTime"], datetime.now(UTC))
                if data["status"] == "enabled"
                else None,
            ),
        )
        row = await cur.fetchone()
        if row:
            await cur.execute(
                "INSERT INTO trade_agent_strategy_revision(strategy_id,version,prompt,definition) "
                "VALUES(%s,1,%s,%s)",
                (row["id"], draft["prompt"], Jsonb(draft["result"]["definition"])),
            )
            return view(row)
        await cur.execute(
            "SELECT * FROM trade_agent_strategy WHERE user_id=%s AND client_request_id=%s",
            (user, data["clientRequestId"]),
        )
        row = await cur.fetchone()
        assert row
        return view(row)


async def update_strategy(
    pool: Connectable, user: int, sid: int, data: dict[str, Any]
) -> dict[str, Any]:
    async with (
        pool.connection() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT * FROM trade_agent_strategy WHERE user_id=%s AND id=%s FOR UPDATE", (user, sid)
        )
        row = await cur.fetchone()
        if not row:
            raise AppError(404, 40400, "策略不存在")
        if row["version"] != data["expectedVersion"]:
            raise AppError(409, 40900, "策略已更新，请刷新后重试")
        if row["status"] == "archived":
            raise AppError(409, 40900, "已归档策略不可修改")
        version = row["version"] + 1
        if data.get("draftId"):
            await cur.execute(
                "SELECT prompt,result FROM trade_agent_strategy_draft "
                "WHERE id=%s AND user_id=%s AND status='ready'",
                (data["draftId"], user),
            )
            draft = await cur.fetchone()
            if not draft:
                raise AppError(400, 40000, "策略草稿不可用")
            prompt, definition = draft["prompt"], draft["result"]["definition"]
        else:
            await cur.execute(
                "SELECT prompt,definition FROM trade_agent_strategy_revision "
                "WHERE strategy_id=%s AND version=%s",
                (sid, row["version"]),
            )
            previous = await cur.fetchone()
            assert previous
            prompt, definition = previous["prompt"], previous["definition"]
        status = data.get("status") or row["status"]
        clock = data.get("scheduleTime") or row["schedule_time"]
        await cur.execute(
            "INSERT INTO trade_agent_strategy_revision(strategy_id,version,prompt,definition) "
            "VALUES(%s,%s,%s,%s)",
            (sid, version, prompt, Jsonb(definition)),
        )
        await cur.execute(
            "UPDATE trade_agent_strategy SET version=%s,name=%s,status=%s,schedule_time=%s,"
            "trading_days_only=%s,email_enabled=%s,notify_mode=%s,next_run_at=%s,updated_at=now() "
            "WHERE id=%s RETURNING *",
            (
                version,
                definition["name"],
                status,
                clock,
                data.get("tradingDaysOnly", row["trading_days_only"]),
                data.get("emailEnabled", row["email_enabled"]),
                data.get("notifyMode", row["notify_mode"]),
                next_due(clock, datetime.now(UTC)) if status == "enabled" else None,
                sid,
            ),
        )
        result = await cur.fetchone()
        assert result
        return view(result)


async def enqueue(pool: Connectable, user: int, sid: int, request: str) -> dict[str, Any]:
    async with (
        pool.connection() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT * FROM trade_agent_strategy WHERE id=%s AND user_id=%s FOR UPDATE", (sid, user)
        )
        row = await cur.fetchone()
        if not row:
            raise AppError(404, 40400, "策略不存在")
        await cur.execute(
            "SELECT * FROM trade_agent_strategy_execution WHERE strategy_id=%s AND slot=%s",
            (sid, "manual:" + request),
        )
        existing = await cur.fetchone()
        if existing:
            return view(existing)
        if row["status"] == "archived":
            raise AppError(409, 40900, "策略已归档")
        await cur.execute(
            "SELECT 1 FROM trade_agent_strategy_execution WHERE strategy_id=%s "
            "AND status IN ('queued','running')",
            (sid,),
        )
        if await cur.fetchone():
            raise AppError(409, 40900, "该策略已有进行中的运行")
        await cur.execute(
            "INSERT INTO trade_agent_strategy_execution(strategy_id,version,user_id,slot,"
            "scheduled_for,settings) VALUES(%s,%s,%s,%s,now(),%s) RETURNING *",
            (sid, row["version"], user, "manual:" + request, Jsonb(row_settings(row))),
        )
        result = await cur.fetchone()
        assert result
        return view(result)


def row_settings(row: dict[str, Any]) -> dict[str, Any]:
    return {key: row[key] for key in ("name", "trading_days_only", "email_enabled", "notify_mode")}


async def schedule_due(pool: Connectable, now: datetime) -> None:
    async with (
        pool.connection() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "SELECT * FROM trade_agent_strategy WHERE status='enabled' AND next_run_at<=%s "
            "ORDER BY next_run_at LIMIT 50 FOR UPDATE SKIP LOCKED",
            (now,),
        )
        for row in await cur.fetchall():
            scheduled = row["next_run_at"]
            missed = now - scheduled > timedelta(minutes=30)
            await cur.execute(
                "SELECT 1 FROM trade_agent_strategy_execution WHERE strategy_id=%s "
                "AND status IN ('queued','running')",
                (row["id"],),
            )
            busy = await cur.fetchone() is not None
            await cur.execute(
                "INSERT INTO trade_agent_strategy_execution(strategy_id,version,user_id,slot,"
                "scheduled_for,settings,status,error,finished_at) "
                "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT(strategy_id,slot) DO NOTHING",
                (
                    row["id"],
                    row["version"],
                    row["user_id"],
                    "daily:" + scheduled.isoformat(),
                    scheduled,
                    Jsonb(row_settings(row)),
                    "missed" if missed or busy else "queued",
                    "错过执行宽限时间" if missed else "上次运行尚未结束" if busy else None,
                    now if missed or busy else None,
                ),
            )
            await cur.execute(
                "UPDATE trade_agent_strategy SET next_run_at=%s WHERE id=%s",
                (next_due(row["schedule_time"], now), row["id"]),
            )


async def claim_execution(pool: Connectable) -> dict[str, Any] | None:
    return await one(
        pool,
        "UPDATE trade_agent_strategy_execution SET status='running' WHERE id=("
        "SELECT id FROM trade_agent_strategy_execution WHERE status='queued' "
        "AND (result->>'retryAfter' IS NULL OR (result->>'retryAfter')::bigint "
        "<= extract(epoch FROM now())*1000) "
        "ORDER BY scheduled_for LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *",
        (),
    )


async def execution_run(
    pool: Connectable, execution: dict[str, Any], symbols: list[str], question: str
) -> runs.RunRecord:
    async with pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
        await cur.execute(
            "INSERT INTO trade_agent_conversation(user_id,title) VALUES(%s,%s) RETURNING id",
            (execution["user_id"], execution["settings"]["name"]),
        )
        row = await cur.fetchone()
        assert row
        conversation = row[0]
        await cur.execute(
            "INSERT INTO trade_agent_run"
            "(user_id,conversation_id,client_request_id,question,symbols,status) "
            "VALUES(%s,%s,%s,%s,%s,'queued') RETURNING id",
            (
                execution["user_id"],
                conversation,
                f"strategy-execution-{execution['id']}",
                question,
                symbols,
            ),
        )
        row = await cur.fetchone()
        assert row
        run_id = row[0]
        await cur.execute(
            "UPDATE trade_agent_strategy_execution SET run_id=%s WHERE id=%s",
            (run_id, execution["id"]),
        )
        await cur.execute(
            "INSERT INTO trade_agent_message(conversation_id,role,content,run_id) "
            "VALUES(%s,'user',%s,%s)",
            (conversation, question, run_id),
        )
    result = await runs.get_run(pool, execution["user_id"], run_id)
    assert result
    return result


async def finish_execution(
    pool: Connectable,
    eid: int,
    status: str,
    result: dict[str, Any],
    error: str | None = None,
    contact_version: int | None = None,
) -> None:
    async with (
        pool.connection() as conn,
        conn.transaction(),
        conn.cursor(row_factory=dict_row) as cur,
    ):
        await cur.execute(
            "UPDATE trade_agent_strategy_execution "
            "SET status=%s,result=%s,error=%s,finished_at=now() "
            "WHERE id=%s AND status IN ('queued','running') RETURNING *",
            (status, Jsonb(result), error, eid),
        )
        row = await cur.fetchone()
        if not row:
            return
        settings = row["settings"]
        notify = (
            settings["notify_mode"] == "always"
            or status != "succeeded"
            or result.get("outcome") == "triggered"
            or result.get("outcome") == "insufficient_data"
        )
        if not notify:
            return
        summary = str(result.get("summary") or error or "分析完成")[:500]
        await cur.execute(
            "INSERT INTO trade_agent_notification(user_id,execution_id,strategy_id,title,summary) "
            "VALUES(%s,%s,%s,%s,%s) ON CONFLICT(execution_id) DO NOTHING",
            (row["user_id"], eid, row["strategy_id"], settings["name"], summary),
        )
        if settings["email_enabled"]:
            await cur.execute(
                "INSERT INTO trade_agent_delivery"
                "(execution_id,user_id,contact_version,status,error) "
                "VALUES(%s,%s,%s,%s,%s) ON CONFLICT(execution_id) DO NOTHING",
                (
                    eid,
                    row["user_id"],
                    contact_version if contact_version is not None else -1,
                    "pending" if contact_version is not None else "failed",
                    None if contact_version is not None else "未能获取已验证邮箱",
                ),
            )


async def recover(pool: Connectable) -> None:
    # Running executions are interrupted, queued executions remain durable and restart normally.
    active = await many(
        pool, "SELECT id FROM trade_agent_strategy_execution WHERE status='running'", ()
    )
    for row in active:
        saved = await one(
            pool, "SELECT result FROM trade_agent_strategy_execution WHERE id=%s", (row["id"],)
        )
        await finish_execution(
            pool,
            row["id"],
            "interrupted",
            (saved or {}).get("result") or {},
            "服务重启，运行被中断",
        )
    drafts = await many(
        pool, "SELECT id FROM trade_agent_strategy_draft WHERE status='running'", ()
    )
    for row in drafts:
        await finish_draft(
            pool, row["id"], {"status": "failed", "questions": ["服务重启，请重新生成策略"]}
        )
