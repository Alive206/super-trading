"""Owner-scoped, bounded complete conversation turns for a new run."""

from __future__ import annotations

from typing import Any

from agent.store import runs
from shared.db import Connectable


async def load_history(pool: Connectable, run: runs.RunRecord) -> list[dict[str, Any]]:
    records = await runs.history_before_run(pool, run)
    pairs: list[list[dict[str, Any]]] = []
    question: runs.MessageRecord | None = None
    for record in records:
        if record.role == "user":
            question = record
        elif question is not None and record.run_id == question.run_id:
            pairs.append(
                [
                    {"role": "user", "content": question.content},
                    {"role": "assistant", "content": record.content, "symbols": record.symbols},
                ]
            )
            question = None
    selected: list[list[dict[str, Any]]] = []
    size = 0
    for pair in reversed(pairs[-6:]):
        length = sum(len(m["content"]) for m in pair)
        if size + length > 12000:
            break
        selected.append(pair)
        size += length
    return [item for pair in reversed(selected) for item in pair]
