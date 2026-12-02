"""Public execution events; never emit private reasoning or provider metadata."""

from __future__ import annotations

import time
from typing import Any

from langgraph.config import get_stream_writer


def emit(event_type: str, **payload: Any) -> None:
    get_stream_writer()({"type": event_type, **payload})


def trace(step_id: str, title: str, status: str, message: str, **details: Any) -> None:
    emit(
        "trace",
        id=step_id,
        callId=details.pop("callId", step_id),
        time=int(time.time() * 1000),
        title=title,
        status=status,
        message=message,
        **details,
    )
