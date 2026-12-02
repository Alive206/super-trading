"""Model-visible tool contracts. Runtime identity is never a model argument."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from agent.tools.chart_analysis import AnalysisRequest


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SymbolArgs(EmptyArgs):
    symbol: str = Field(pattern=r"^\d{6}\.(SH|SZ|BJ)$")


class SearchArgs(EmptyArgs):
    query: str = Field(min_length=1, max_length=32)


class BarsArgs(SymbolArgs):
    limit: int = Field(default=300, ge=20, le=500)


class TechnicalArgs(AnalysisRequest):
    datasetId: str = Field(min_length=1, max_length=80, description="get_bars返回的数据集编号")


@dataclass(frozen=True)
class ToolSpec:
    name: str
    title: str
    description: str
    args: type[BaseModel]

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.args.model_json_schema(),
            },
        }


TOOLS = {
    spec.name: spec
    for spec in [
        ToolSpec(
            "search_symbols", "搜索标的", "按股票名称、代码搜索；多个候选时向用户澄清。", SearchArgs
        ),
        ToolSpec("get_watchlist", "读取自选股", "只读取当前用户自选股。", EmptyArgs),
        ToolSpec(
            "get_bars",
            "查询日线",
            "查询日线及实际复权口径，返回datasetId和可引用量价证据。",
            BarsArgs,
        ),
        ToolSpec("get_quote", "查询实时报价", "查询最新报价与盘口，不复权。", SymbolArgs),
        ToolSpec("get_intraday", "查询分时", "查询最新交易日分时行情。", SymbolArgs),
        ToolSpec(
            "get_stock_news", "查询个股新闻", "读取近十天新闻，保留日期和原文来源。", SymbolArgs
        ),
        ToolSpec("get_hot_stocks", "查询人气榜", "查询股票人气榜，不等同于资金流。", EmptyArgs),
        ToolSpec("get_fund_flow", "查询个股资金流", "查询个股资金流及实际日期。", SymbolArgs),
        ToolSpec("get_financials", "查询财务披露", "查询财务报告期和财务数据。", SymbolArgs),
        ToolSpec("get_market_indices", "查询市场指数", "查询大盘指数快照。", EmptyArgs),
        ToolSpec("get_sector_overview", "查询板块概览", "查询板块概览和来源数据。", EmptyArgs),
        ToolSpec(
            "analyze_technical",
            "技术研究",
            "技术研究子图：使用已有datasetId计算指标、"
            "检验情景、绘图并等待浏览器回执。先调用get_bars。",
            TechnicalArgs,
        ),
    ]
}
