from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from agent.graph.runtime import RunContext
from agent.strategies.compiler import build_compiler
from agent.strategies.rules import Definition, Expression, evaluate, next_due
from agent.tools.indicators import Bar


def definition() -> dict[str, Any]:
    return {
        "name": "量价观察",
        "universe": {"type": "fixed", "symbols": ["600519.SH"]},
        "condition": {
            "op": "and",
            "args": [
                {
                    "op": "cross_above",
                    "left": {"field": "close"},
                    "right": {"field": "close", "indicator": "SMA", "window": 20},
                },
                {
                    "op": "gt",
                    "left": {"field": "volume"},
                    "right": {
                        "op": "mul",
                        "args": [
                            {"field": "volume", "indicator": "SMA", "window": 5, "lag": 1},
                            {"constant": "1.5"},
                        ],
                    },
                },
            ],
        },
    }


def bars() -> list[Bar]:
    return [
        Bar(
            date(2026, 11, 1) + timedelta(days=i),
            10,
            12,
            9,
            12 if i == 20 else 10,
            160 if i == 20 else 100,
            adjusted=True,
        )
        for i in range(21)
    ]


def test_cross_requires_previous_bar_and_volume_baseline_excludes_current() -> None:
    rule = Definition.model_validate(definition()).condition
    result = evaluate(rule, bars())
    assert result["value"] is True
    assert result["children"][1]["right"] == "150.0"
    assert evaluate(rule, bars()[-20:])["value"] is None
    # A price already above MA is not another crossing.
    assert evaluate(rule, [*bars(), Bar(date(2026, 11, 22), 12, 13, 11, 13, 200)])["value"] is False


@pytest.mark.parametrize(
    ("op", "known", "expected"),
    [
        ("and", False, False),
        ("and", True, None),
        ("or", True, True),
        ("or", False, None),
    ],
)
def test_unknown_truth_table(op: str, known: bool, expected: bool | None) -> None:
    rule = Expression.model_validate(
        {
            "op": op,
            "args": [
                {
                    "op": "gt",
                    "left": {"constant": "2" if known else "0"},
                    "right": {"constant": "1"},
                },
                {"op": "gt", "left": {"field": "close"}, "right": {"constant": "1"}},
            ],
        }
    )
    assert evaluate(rule, [])["value"] is expected


def test_definition_rejects_code_invalid_type_nonfinite_and_unsupported_capability() -> None:
    changes: list[dict[str, Any]] = [
        {"condition": {"constant": "NaN"}},
        {"condition": {"op": "gt", "left": {"constant": "1"}, "right": {"constant": "0"}}},
        {"condition": {"field": "close", "indicator": "RSI"}},
        {"code": "import os"},
        {"universe": {"type": "fixed", "symbols": ["rb2601.SHF"]}},
    ]
    for change in changes:
        with pytest.raises(ValidationError):
            Definition.model_validate({**definition(), **change})


def test_schedule_uses_shanghai_and_rolls_to_next_day() -> None:
    now = datetime(2026, 12, 2, 7, 59, tzinfo=UTC)
    assert next_due("16:00", now).astimezone(UTC) == datetime(2026, 12, 2, 8, tzinfo=UTC)
    assert next_due("16:00", now + timedelta(minutes=2)).day == 3
    with pytest.raises(ValueError):
        next_due("09:30", now)


async def test_compiler_resolves_name_and_never_enables_strategy() -> None:
    model = AsyncMock()
    model.ainvoke.side_effect = [
        AIMessage(content='{"queries":["贵州茅台"]}'),
        AIMessage(content=json.dumps({"definition": definition(), "questions": []})),
    ]
    ingest = AsyncMock()
    ingest.overview.return_value = {"items": [{"name": "沪深300", "date": "2026-12-15"}]}
    ingest.bars.return_value = bars()
    ingest.search.return_value = [{"symbol": "600519.SH", "name": "贵州茅台"}]
    output = await build_compiler().ainvoke(
        {"prompt": "贵州茅台收盘上穿20日均线且放量1.5倍"},
        context=RunContext(model, ingest, "compile-test"),
    )
    assert output["result"]["status"] == "ready"
    ingest.search.assert_awaited_once_with("贵州茅台", "compile-test")
    assert "status" not in output["result"]["definition"]


async def test_compiler_clarifies_ambiguity_without_building_rules() -> None:
    model = AsyncMock()
    model.ainvoke.side_effect = [
        AIMessage(content='{"queries":[]}'),
        AIMessage(content='{"definition":null,"questions":["请指定放量倍数"]}'),
    ]
    output = await build_compiler().ainvoke(
        {"prompt": "帮我每天观察自选股放量"}, context=RunContext(model, AsyncMock(), "clarify-test")
    )
    assert output["result"]["status"] == "clarification"
    assert model.ainvoke.await_count == 2
