"""Visible defaults for the approved whole-market monthly trend preset."""

import re
from typing import Any

from shared.strategy_rules import Definition


def trend_preset(prompt: str) -> Definition | None:
    # Match only the preset's known intent. Additional quantitative or financial requirements
    # go to the compiler rather than being silently dropped by a template.
    if not any(word in prompt for word in ("全市场", "整个市场")):
        return None
    if not any(word in prompt for word in ("上涨趋势", "上升趋势")):
        return None
    if not any(word in prompt for word in ("最强", "筛选", "挑选", "选出")):
        return None
    if re.search(
        r"RSI|MACD|MA\d|成交|放量|市值|资金|财务|涨幅.{0,3}\d|排除|剔除|ST|复权|周线|月线|[<>≤≥]",
        prompt,
        re.IGNORECASE,
    ):
        return None
    if any(word in prompt for word in ("不要", "不使用", "跌势", "下降", "港股", "美股", "期货")):
        return None
    # Only the approved month window and a result count are accepted by this preset.
    if re.search(r"\d+\s*(?:日|天|周|月|年)", prompt):
        return None
    counts = re.findall(r"([1-5一二三四五])\s*只", prompt)
    without_counts = re.sub(r"[1-5一二三四五]\s*只", "", prompt)
    if re.search(
        r"\d|两个月|三个月|半年|一年|一周|两周|三周|一季度|十只|六只|七只|八只|九只", without_counts
    ):
        return None
    # Only known phrases can take the model-free shortcut. Unrecognized requirements must
    # reach the compiler, even when they contain no numbers (e.g. profitable companies only).
    phrases = (
        "整个市场",
        "全市场",
        "上涨趋势",
        "上升趋势",
        "近一个月",
        "一个月",
        "通过指标检查市场",
        "判断具备",
        "标的范围",
        "观察区间",
        "每天",
        "每日",
        "日K",
        "最强",
        "筛选",
        "挑选",
        "选出",
        "股票",
        "并从中",
        "从中",
        "帮我",
        "里面",
        "每天定时",
        "指标",
        "检查",
        "判断",
        "具备",
        "标的",
        "范围",
        "观察",
        "区间",
        "市场",
        "日线",
        "近",
        "从",
        "的",
        "是",
        "并",
    )
    remainder = re.sub(
        "|".join(re.escape(p) for p in sorted(phrases, key=len, reverse=True)), "", without_counts
    )
    if re.sub(r"[\s，。；：、,.!?！？;:\"“”‘’（）()]+", "", remainder):
        return None
    top = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5}.get(counts[-1], 0) if counts else 5
    if counts and not top:
        top = int(counts[-1])

    def sma(window: int) -> dict[str, Any]:
        return {"field": "close", "indicator": "SMA", "window": window}

    return Definition.model_validate(
        {
            "name": f"全市场月度趋势前{top}只",
            "universe": {"type": "market"},
            "adjust": "raw",
            "condition": {
                "op": "and",
                "args": [
                    {"op": "gt", "left": {"field": "close"}, "right": sma(20)},
                    {"op": "gt", "left": sma(5), "right": sma(20)},
                ],
            },
            "selection": {"metric": "return", "window": 20, "top": top},
            "assumptions": [
                "近一个月按20个交易日计算",
                "上涨趋势默认采用收盘价高于20日均线，且5日均线高于20日均线",
                f"趋势强弱按近20个交易日涨幅排序，取前{top}只",
                "市场筛选默认使用不复权日线，除权可能影响涨幅；报告展示实际覆盖数量",
            ],
        }
    )
