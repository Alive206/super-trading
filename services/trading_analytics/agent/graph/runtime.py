"""Run-local data cache, excluded from serializable LangGraph configuration metadata."""

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from agent.tools.indicators import Bar


@dataclass
class ResearchCache:
    bars: dict[str, list[Bar]] = field(default_factory=dict)


@dataclass
class RunContext:
    """Only passed via runtime context, excluded from checkpoint metadata."""

    llm: Any
    ingest: Any
    request_id: str
    user: Any = None
    user_id: int = 0
    history: list[dict[str, Any]] = field(default_factory=list)
    today: date | None = None
    chart_feedback: Callable[[str], Awaitable[str]] | None = None
    clean: Callable[[str], str] = str
    cache: ResearchCache = field(default_factory=ResearchCache)
    datasets: dict[str, list[Bar]] = field(default_factory=dict)
    tool_cache: dict[str, dict[str, Any]] = field(default_factory=dict)
    allowed_symbols: set[str] = field(default_factory=set)
    explicit_symbols: bool = False
    execution_mode: str = "interactive"
    strategy_assessment: dict[str, Any] | None = None
    technical_calls: int = 0
    charts_per_symbol: dict[str, int] = field(default_factory=dict)
    deadline: float = field(default_factory=lambda: time.monotonic() + 180)
    max_model_calls: int = 8
    max_tool_calls: int = 12
    max_input_chars: int = 48000
    redaction_tail: int = 256

    def remaining(self) -> float:
        return max(0.0, self.deadline - time.monotonic())

    def allow_symbols(self, symbols: list[str]) -> None:
        if not self.explicit_symbols:
            for symbol in symbols:
                if len(self.allowed_symbols) < 5:
                    self.allowed_symbols.add(symbol)
