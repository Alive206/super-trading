from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from shared.db import Connectable


class ActiveRunConflictError(Exception):
    """The conversation already has a queued or running run."""


class ConversationNotFoundError(Exception):
    """The conversation does not exist or belongs to another user."""


@dataclass(frozen=True)
class RunRecord:
    id: int
    user_id: int
    conversation_id: int
    client_request_id: str
    question: str
    symbols: list[str]
    requested_model: str | None
    status: str
    model: str | None
    direction: str | None
    confidence: str | None
    result: dict[str, Any] | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True)
class RunEvent:
    run_id: int
    seq: int
    event_type: str
    payload: dict[str, Any]


_RUN_COLUMNS = (
    "id, user_id, conversation_id, client_request_id, question, symbols, requested_model, status, "
    "model, direction, confidence, result, error, created_at, finished_at"
)


def _to_run(row: dict[str, Any]) -> RunRecord:
    return RunRecord(
        id=row["id"],
        user_id=row["user_id"],
        conversation_id=row["conversation_id"],
        client_request_id=row["client_request_id"],
        question=row["question"],
        symbols=list(row["symbols"] or []),
        requested_model=row.get("requested_model"),
        status=row["status"],
        model=row["model"],
        direction=row["direction"],
        confidence=row["confidence"],
        result=row["result"],
        error=row["error"],
        created_at=row["created_at"],
        finished_at=row["finished_at"],
    )


async def create_conversation(pool: Connectable, user_id: int, title: str) -> int:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "INSERT INTO trade_agent_conversation (user_id, title) VALUES (%s, %s) RETURNING id",
            (user_id, title),
        )
        row = await cur.fetchone()
    assert row is not None
    return int(row[0])


async def conversation_owned_by(pool: Connectable, conversation_id: int, user_id: int) -> bool:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT 1 FROM trade_agent_conversation WHERE id = %s AND user_id = %s",
            (conversation_id, user_id),
        )
        return await cur.fetchone() is not None


async def get_run(pool: Connectable, user_id: int, run_id: int) -> RunRecord | None:
    """Return the run only if it belongs to user_id. Other users' runs look like missing runs."""
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            f"SELECT {_RUN_COLUMNS} FROM trade_agent_run WHERE id = %s AND user_id = %s",
            (run_id, user_id),
        )
        row = await cur.fetchone()
    return _to_run(row) if row else None


async def find_by_client_request(
    conn: AsyncConnection[Any], user_id: int, client_request_id: str
) -> RunRecord | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            f"SELECT {_RUN_COLUMNS} FROM trade_agent_run "
            "WHERE user_id = %s AND client_request_id = %s",
            (user_id, client_request_id),
        )
        row = await cur.fetchone()
    return _to_run(row) if row else None


async def create_run(
    pool: Connectable,
    *,
    user_id: int,
    conversation_id: int,
    client_request_id: str,
    question: str,
    symbols: list[str],
) -> tuple[RunRecord, bool]:
    """Create a run. Returns (run, created).

    created is False when (user_id, client_request_id) already exists: the caller gets the existing
    run and must not execute it again. Raises ActiveRunConflictError when the conversation already
    has a queued or running run.
    """
    async with pool.connection() as conn:
        existing = await find_by_client_request(conn, user_id, client_request_id)
        if existing is not None:
            return existing, False
        try:
            async with conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    f"""
                    INSERT INTO trade_agent_run
                        (user_id, conversation_id, client_request_id, question, symbols, status)
                    VALUES (%s, %s, %s, %s, %s, 'queued')
                    RETURNING {_RUN_COLUMNS}
                    """,
                    (user_id, conversation_id, client_request_id, question, symbols),
                )
                row = await cur.fetchone()
            assert row is not None
            return _to_run(row), True
        except Exception as exc:
            # 两个唯一约束：(user_id, client_request_id) 与 每个会话的活跃运行。
            # 并发的同一 client_request_id 也会落到这里，此时重新读取已存在的记录。
            if _is_unique_violation(exc, "trade_agent_run_one_active_per_conversation"):
                raise ActiveRunConflictError from exc
            if _is_unique_violation(exc, "trade_agent_run_user_id_client_request_id_key"):
                again = await find_by_client_request(conn, user_id, client_request_id)
                if again is not None:
                    return again, False
            raise


def _is_unique_violation(exc: Exception, constraint: str) -> bool:
    from psycopg import errors

    return isinstance(exc, errors.UniqueViolation) and constraint in str(exc)


async def set_status(
    pool: Connectable,
    run_id: int,
    status: str,
    *,
    model: str | None = None,
    direction: str | None = None,
    confidence: str | None = None,
    result: dict[str, Any] | None = None,
    error: str | None = None,
    finished: bool = False,
) -> None:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE trade_agent_run SET
                status = %s,
                model = COALESCE(%s, model),
                direction = COALESCE(%s, direction),
                confidence = COALESCE(%s, confidence),
                result = COALESCE(%s, result),
                error = COALESCE(%s, error),
                finished_at = CASE WHEN %s THEN now() ELSE finished_at END
            WHERE id = %s
            """,
            (
                status,
                model,
                direction,
                confidence,
                Jsonb(result) if result is not None else None,
                error,
                finished,
                run_id,
            ),
        )


async def append_event(
    pool: Connectable, run_id: int, event_type: str, payload: dict[str, Any]
) -> int:
    """Append an event and return its seq. seq is per run, starting at 1."""
    async with pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
        # Runner and browser acknowledgements can append concurrently.
        await cur.execute("SELECT id FROM trade_agent_run WHERE id = %s FOR UPDATE", (run_id,))
        await cur.execute(
            """
            INSERT INTO trade_agent_run_event (run_id, seq, event_type, payload)
            VALUES (
                %s,
                COALESCE((SELECT max(seq) FROM trade_agent_run_event WHERE run_id = %s), 0) + 1,
                %s,
                %s
            )
            RETURNING seq
            """,
            (run_id, run_id, event_type, Jsonb(payload)),
        )
        row = await cur.fetchone()
    assert row is not None
    return int(row[0])


async def chart_artifacts(pool: Connectable, run_id: int) -> list[dict[str, Any]]:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT payload FROM trade_agent_run_event "
            "WHERE run_id = %s AND event_type = 'chart' ORDER BY seq", (run_id,),
        )
        rows = await cur.fetchall()
    return [row[0] for row in rows]


async def trace_events(pool: Connectable, run_id: int) -> list[dict[str, Any]]:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT seq, payload FROM trade_agent_run_event "
            "WHERE run_id = %s AND event_type = 'trace' ORDER BY seq", (run_id,),
        )
        rows = await cur.fetchall()
    return [{**payload, "seq": seq} for seq, payload in rows]


async def acknowledge_chart(
    pool: Connectable, run_id: int, chart_id: str, status: str,
) -> bool:
    async with pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
        await cur.execute("SELECT id FROM trade_agent_run WHERE id = %s FOR UPDATE", (run_id,))
        await cur.execute(
            "SELECT 1 FROM trade_agent_run_event WHERE run_id = %s AND event_type = 'chart' "
            "AND payload->>'id' = %s", (run_id, chart_id),
        )
        if await cur.fetchone() is None:
            return False
        await cur.execute(
            "SELECT 1 FROM trade_agent_run_event WHERE run_id = %s "
            "AND event_type = 'chart_result' AND payload->>'chartId' = %s", (run_id, chart_id),
        )
        if await cur.fetchone() is not None:
            return True
        await cur.execute(
            "INSERT INTO trade_agent_run_event (run_id, seq, event_type, payload) "
            "VALUES (%s, (SELECT COALESCE(max(seq), 0)+1 FROM trade_agent_run_event "
            "WHERE run_id = %s), 'chart_result', %s)",
            (run_id, run_id, Jsonb({"chartId": chart_id, "status": status})),
        )
        return True


async def events_after(pool: Connectable, run_id: int, after_seq: int) -> list[RunEvent]:
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT run_id, seq, event_type, payload FROM trade_agent_run_event "
            "WHERE run_id = %s AND seq > %s ORDER BY seq",
            (run_id, after_seq),
        )
        rows = await cur.fetchall()
    return [
        RunEvent(
            run_id=r["run_id"],
            seq=r["seq"],
            event_type=r["event_type"],
            payload=r["payload"] if isinstance(r["payload"], dict) else json.loads(r["payload"]),
        )
        for r in rows
    ]


async def interrupt_stale_runs(pool: Connectable) -> int:
    """On startup, mark runs left in queued or running by a crashed process as interrupted.

    In-process tasks die with the process, so these runs can never finish. Marking them frees the
    conversation's single active slot.
    """
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            """
            UPDATE trade_agent_run
            SET status = 'interrupted', error = '服务重启，运行被中断', finished_at = now()
            WHERE status IN ('queued', 'running')
            """
        )
        return int(cur.rowcount)


@dataclass(frozen=True)
class ConversationRecord:
    id: int
    user_id: int
    title: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class MessageRecord:
    id: int
    conversation_id: int
    role: str
    content: str
    run_id: int | None
    created_at: datetime
    symbols: list[str] = field(default_factory=list)


def _to_conversation(row: dict[str, Any]) -> ConversationRecord:
    return ConversationRecord(
        id=row["id"],
        user_id=row["user_id"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _to_message(row: dict[str, Any]) -> MessageRecord:
    return MessageRecord(
        id=row["id"],
        conversation_id=row["conversation_id"],
        role=row["role"],
        content=row["content"],
        run_id=row["run_id"],
        created_at=row["created_at"],
        symbols=list(row.get("history_symbols") or []),
    )


async def get_conversation(
    pool: Connectable, user_id: int, conversation_id: int
) -> ConversationRecord | None:
    """Return the conversation only for its owner. Other users see nothing."""
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, user_id, title, created_at, updated_at FROM trade_agent_conversation "
            "WHERE id = %s AND user_id = %s",
            (conversation_id, user_id),
        )
        row = await cur.fetchone()
    return _to_conversation(row) if row else None


async def list_conversations(
    pool: Connectable, user_id: int, limit: int
) -> list[ConversationRecord]:
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, user_id, title, created_at, updated_at FROM trade_agent_conversation "
            "WHERE user_id = %s ORDER BY updated_at DESC, id DESC LIMIT %s",
            (user_id, limit),
        )
        rows = await cur.fetchall()
    return [_to_conversation(r) for r in rows]


async def list_messages(pool: Connectable, conversation_id: int, limit: int) -> list[MessageRecord]:
    """The most recent `limit` messages, oldest first."""
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, conversation_id, role, content, run_id, created_at FROM ("
            "  SELECT id, conversation_id, role, content, run_id, created_at "
            "  FROM trade_agent_message WHERE conversation_id = %s ORDER BY id DESC LIMIT %s"
            ") recent ORDER BY id ASC",
            (conversation_id, limit),
        )
        rows = await cur.fetchall()
    return [_to_message(r) for r in rows]


async def history_before_run(pool: Connectable, run: RunRecord) -> list[MessageRecord]:
    """Only this owner's completed turns before the current run; latest bounded window."""
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT m.*, COALESCE(r.result->'symbols', to_jsonb(r.symbols)) AS history_symbols "
            "FROM trade_agent_message m "
            "JOIN trade_agent_conversation c ON c.id = m.conversation_id "
            "JOIN trade_agent_run r ON r.id = m.run_id "
            "WHERE c.id = %s AND c.user_id = %s AND r.id < %s "
            "AND r.status = 'succeeded' ORDER BY m.id DESC LIMIT 24",
            (run.conversation_id, run.user_id, run.id),
        )
        rows = await cur.fetchall()
    return [_to_message(r) for r in reversed(rows)]


async def create_run_with_message(
    pool: Connectable,
    *,
    user_id: int,
    conversation_id: int,
    client_request_id: str,
    question: str,
    symbols: list[str],
    requested_model: str | None = None,
) -> tuple[RunRecord, bool]:
    """Create the run and its user message in one transaction.

    The message is written only when the run is new. A replayed request (same client_request_id)
    returns the existing run and writes nothing, so the conversation never gets a duplicate
    question.
    """
    async with pool.connection() as conn, conn.transaction():
        existing = await find_by_client_request(conn, user_id, client_request_id)
        if existing is not None:
            return existing, False
        try:
            async with conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    f"""
                    INSERT INTO trade_agent_run
                        (user_id, conversation_id, client_request_id, question, symbols,
                         requested_model, status)
                    VALUES (%s, %s, %s, %s, %s, %s, 'queued')
                    RETURNING {_RUN_COLUMNS}
                    """,
                    (
                        user_id,
                        conversation_id,
                        client_request_id,
                        question,
                        symbols,
                        requested_model,
                    ),
                )
                row = await cur.fetchone()
            assert row is not None
            run = _to_run(row)
            async with conn.cursor() as cur:
                await cur.execute(
                    "INSERT INTO trade_agent_message (conversation_id, role, content, run_id) "
                    "VALUES (%s, 'user', %s, %s)",
                    (conversation_id, question, run.id),
                )
                await cur.execute(
                    "UPDATE trade_agent_conversation SET updated_at = now() WHERE id = %s",
                    (conversation_id,),
                )
            return run, True
        except Exception as exc:
            if _is_unique_violation(exc, "trade_agent_run_one_active_per_conversation"):
                raise ActiveRunConflictError from exc
            if _is_unique_violation(exc, "trade_agent_run_user_id_client_request_id_key"):
                again = await find_by_client_request(conn, user_id, client_request_id)
                if again is not None:
                    return again, False
            raise


async def complete_run_with_reply(
    pool: Connectable,
    run_id: int,
    conversation_id: int,
    *,
    answer: str,
    confidence: str | None,
    result: dict[str, Any],
) -> None:
    """Mark the run succeeded and store the assistant reply in one transaction.

    The reply and the status change commit together, so a refresh never shows a finished run without
    its answer, or an answer attached to a run that did not finish.
    """
    async with pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
        await cur.execute(
            """
                UPDATE trade_agent_run SET
                    status = 'succeeded',
                    confidence = %s,
                    result = %s,
                    finished_at = now()
                WHERE id = %s
                """,
            (confidence, Jsonb(result), run_id),
        )
        await cur.execute(
            "INSERT INTO trade_agent_message (conversation_id, role, content, run_id) "
            "VALUES (%s, 'assistant', %s, %s)",
            (conversation_id, answer, run_id),
        )
        await cur.execute(
            "UPDATE trade_agent_conversation SET updated_at = now() WHERE id = %s",
            (conversation_id,),
        )


async def rename_conversation(
    pool: Connectable, user_id: int, conversation_id: int, title: str
) -> ConversationRecord | None:
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "UPDATE trade_agent_conversation SET title = %s, updated_at = now() "
            "WHERE id = %s AND user_id = %s "
            "RETURNING id, user_id, title, created_at, updated_at",
            (title, conversation_id, user_id),
        )
        row = await cur.fetchone()
    return _to_conversation(row) if row else None


async def has_active_run(pool: Connectable, conversation_id: int) -> bool:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT 1 FROM trade_agent_run WHERE conversation_id = %s "
            "AND status IN ('queued', 'running') LIMIT 1",
            (conversation_id,),
        )
        return await cur.fetchone() is not None


async def delete_conversation(pool: Connectable, user_id: int, conversation_id: int) -> bool:
    """Delete a conversation with its messages and runs (the foreign keys cascade). Returns False
    when the conversation does not exist or belongs to someone else."""
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "DELETE FROM trade_agent_conversation WHERE id = %s AND user_id = %s",
            (conversation_id, user_id),
        )
        return int(cur.rowcount) > 0


async def get_active_run(pool: Connectable, conversation_id: int) -> RunRecord | None:
    """The conversation's queued or running run, if any. The browser uses it to resume streaming."""
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            f"SELECT {_RUN_COLUMNS} FROM trade_agent_run "
            "WHERE conversation_id = %s AND status IN ('queued', 'running') "
            "ORDER BY id DESC LIMIT 1",
            (conversation_id,),
        )
        row = await cur.fetchone()
    return _to_run(row) if row else None


async def get_run_by_id(pool: Connectable, run_id: int) -> RunRecord | None:
    """Look up a run without an owner check. Only for the event stream, which has already checked
    ownership before it starts, to decide whether the run has finished."""
    async with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(f"SELECT {_RUN_COLUMNS} FROM trade_agent_run WHERE id = %s", (run_id,))
        row = await cur.fetchone()
    return _to_run(row) if row else None
