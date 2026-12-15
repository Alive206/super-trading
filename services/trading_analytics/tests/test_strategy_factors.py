from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from langgraph.runtime import Runtime
from pydantic import ValidationError

from agent.graph.runtime import RunContext
from agent.strategies.generation import CompileState, validate_draft
from ingest.services.screening import assess_candidate
from shared.market_types import Bar
from shared.strategy_rules import (
    Definition,
    Expression,
    evaluate_definition,
    number,
    required_samples,
)


def definition() -> Definition:
    return Definition.model_validate(
        {
            "name": "多因子",
            "adjust": "raw",
            "universe": {"type": "fixed", "symbols": ["600519.SH"]},
            "condition": {"op": "gt", "left": {"field": "close"}, "right": {"constant": "0"}},
            "minimumScore": 60,
            "factors": [
                {
                    "id": "trend",
                    "name": "趋势",
                    "rationale": "观察相对均线强弱",
                    "weight": "3",
                    "evidenceIds": ["e1"],
                    "condition": {
                        "op": "gt",
                        "left": {"field": "close"},
                        "right": {"field": "close", "indicator": "SMA", "window": 20},
                    },
                },
                {
                    "id": "volume",
                    "name": "量能",
                    "rationale": "观察量能参与",
                    "weight": "1",
                    "evidenceIds": ["e1"],
                    "condition": {
                        "op": "gt",
                        "left": {"field": "volume"},
                        "right": {"constant": "200"},
                    },
                },
            ],
        }
    )


def bars() -> list[Bar]:
    return [Bar(date(2026, 1, 1) + timedelta(days=i), 10, 12, 9, 10 + i, 100) for i in range(60)]


def test_weighted_score_missing_and_required_history() -> None:
    d = definition()
    assert required_samples(d) == 20
    result = evaluate_definition(d, bars())
    assert result["factorScore"] == "75.00"
    assert result["value"] is True
    assert evaluate_definition(d, bars()[:5])["factorScore"] is None
    assert evaluate_definition(d, bars()[:5])["value"] is None
    d.minimumScore = 80
    assert evaluate_definition(d, bars())["value"] is False


def test_arithmetic_and_zero_denominator() -> None:
    for op, expected in [("div", "2"), ("sub", "2"), ("add", "6"), ("mul", "8")]:
        expr = Expression.model_validate({"op": op, "args": [{"constant": "4"}, {"constant": "2"}]})
        assert str(number(expr, [])) == expected
    assert (
        number(Expression(op="div", args=[Expression(constant="4"), Expression(constant="0")]), [])
        is None
    )


@pytest.mark.parametrize("weight", ["0", "-1", "NaN", "Infinity"])
def test_invalid_weights_rejected(weight: str) -> None:
    raw = definition().model_dump()
    raw["factors"][0]["weight"] = weight
    with pytest.raises(ValidationError):
        Definition.model_validate(raw)


async def test_history_is_descriptive_and_references_are_checked() -> None:
    d = definition()
    ctx = RunContext(AsyncMock(), AsyncMock(), "factor-test", today=date(2026, 3, 1))
    ctx.datasets["600519.SH"] = bars()
    state: CompileState = {
        "result": {"status": "ready", "definition": d.model_dump()},
        "evidence": [{"id": "e1"}],
    }
    with patch("agent.strategies.generation.trace"):
        result = await validate_draft(state, Runtime(context=ctx))
    validation = result["result"]["validation"]
    assert validation["status"] == "descriptive_only"
    assert validation["items"][0]["observations"] == 36
    assert validation["items"][0]["triggered"] == 36
    state["evidence"] = [{"id": "different"}]
    assert (await validate_draft(state, Runtime(context=ctx)))["result"]["status"] == "failed"


def test_market_ranking_uses_weighted_factors_instead_of_return() -> None:
    from decimal import Decimal

    from shared.strategy_rules import Selection, Universe

    d = definition()
    d.universe = Universe(type="market")
    d.selection = Selection(metric="factor_score")
    history = bars()
    rows = [
        {
            "trade_date": b.trade_date,
            "open": Decimal(str(b.open)),
            "high": Decimal(str(b.high)),
            "low": Decimal(str(b.low)),
            "close": Decimal(str(b.close)),
            "volume": b.volume,
            "factor": None,
        }
        for b in history
    ]
    result, reason = assess_candidate(
        d, rows, history[-1].trade_date, [b.trade_date for b in history]
    )
    assert reason == "eligible"
    assert result and Decimal(result["score"]) == 75
    assert len(result["factors"]) == 2
