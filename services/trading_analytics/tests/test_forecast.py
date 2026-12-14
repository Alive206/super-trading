from datetime import date

import pytest

from agent.graph.forecast import TITLE, ensure_forecast, forecast_problems, incomplete_response
from tests.react_fakes import ScriptedModel, call, forecast_answer
from tests.test_graph_behaviour import TODAY, FakeIngest, _bars
from tests.test_react import run_model


def evidence(symbol: str = "600519.SH", ref: str = "E1") -> list[dict[str, object]]:
    return [
        {
            "id": ref,
            "symbol": symbol,
            "kind": "price",
            "published": "2026-11-28",
            "text": "收盘118元，处于均线附近",
            "numbers": {"close": 118},
        }
    ]


def test_final_summary_requires_both_horizons_conditions_and_same_symbol_evidence() -> None:
    good = forecast_answer("分析数据 [E1]。")
    assert not forecast_problems(good, evidence(), ["600519.SH"])
    assert forecast_problems("只有行情列表 [E1]。", evidence(), ["600519.SH"])
    assert forecast_problems(good.replace("3—5个交易日", "未来数日"), evidence(), ["600519.SH"])
    assert forecast_problems(good.replace("成立条件", "其他说明"), evidence(), ["600519.SH"])
    assert forecast_problems(good, evidence("000001.SZ"), ["600519.SH"])
    assert forecast_problems(good.replace("[E1]", "[E99]"), evidence(), ["600519.SH"])
    assert forecast_problems(good + "\n## 盘口明细\n列表", evidence(), ["600519.SH"])
    assert forecast_problems(good, evidence(), ["600519.SH"], date(2026, 12, 7))


def test_multi_symbol_forecast_cannot_borrow_another_symbols_evidence() -> None:
    answer = (
        forecast_answer("分析", symbol="600519.SH")
        + "\n**000001.SZ**\n"
        + (
            "- 1—2个交易日：看涨 [E1]\n- 3—5个交易日：看涨 [E1]\n"
            "- 成立条件：维持；失效条件：破坏；相关证据[E1]"
        )
    )
    assert forecast_problems(answer, evidence(), ["600519.SH", "000001.SZ"])


def test_unavailable_fallback_is_last_and_never_invents_direction_or_sources() -> None:
    answer, fallback = ensure_forecast("只完成了行情列表。", [], ["600519.SH"], TODAY)
    assert fallback and TITLE in answer and "无法判断" in answer
    assert "[E" not in answer and "看涨" not in answer and "看跌" not in answer
    assert not forecast_problems(answer, [], ["600519.SH"])
    answer, _ = ensure_forecast("分析", evidence(), ["600519.SH"], date(2026, 12, 7))
    assert "[E1]" in answer and "过旧" in answer


async def test_missing_summary_repairs_on_second_draft_and_preserves_evidence() -> None:
    model = ScriptedModel(
        [
            call("get_bars", symbol="600519.SH"),
            "只有日线收盘118元 [E1]。",
            forecast_answer("日线收盘118元 [E1]。"),
        ]
    )
    result = await run_model(model, FakeIngest(bars_result=_bars(118)))
    assert result["rounds"] == 2 and result["validation"]["passed"]
    assert TITLE in result["final"] and not result["validation"]["forecastFallback"]
    assert "正文最后必须" in str(model.inputs[-1])


async def test_exhausted_model_cannot_leave_a_report_without_forecast_summary() -> None:
    model = ScriptedModel([call("get_bars", symbol="600519.SH"), "只有日线数据 [E1]。"])
    result = await run_model(model, FakeIngest(bars_result=_bars(118)), max_model_calls=2)
    assert len(model.inputs) == 2
    assert result["validation"]["forecastFallback"]
    assert result["validation"]["passed"] is False
    assert TITLE in result["final"] and "无法判断" in result["final"] and "[E1]" in result["final"]


@pytest.mark.parametrize(
    "metadata",
    [
        {"finish_reason": "length"},
        {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}},
    ],
)
def test_truncated_responses_require_repair(metadata: dict[str, object]) -> None:
    assert incomplete_response(metadata)
