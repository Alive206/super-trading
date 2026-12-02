from __future__ import annotations

import re
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from ingest.datasource.errors import SourceError, SourceRateLimitedError
from ingest.datasource.symbols import is_symbol
from ingest.routers.live_models import MarketResponse
from ingest.services import insights
from shared.http import AppError, ok

router = APIRouter(prefix="/internal/market/stocks")


class ResearchModel(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)


class TrendPoint(ResearchModel):
    date: str
    value: float


class Sector(ResearchModel):
    code: str
    name: str
    changePct: float
    price: float | None


class SectorList(ResearchModel):
    items: list[Sector]


class TrendList(ResearchModel):
    points: list[TrendPoint]


class FlowWindow(ResearchModel):
    days: int
    netAmount: float | None
    netRatio: float | None


class IndustryFlow(ResearchModel):
    name: str
    netAmount: float | None
    netRatio: float | None
    changePct: float | None
    rank: int | None
    total: int
    points: list[TrendPoint]


class FlowData(ResearchModel):
    symbol: str
    date: str | None
    points: list[TrendPoint]
    windows: list[FlowWindow]
    sector: IndustryFlow | None
    errors: list[str]


class ResearchTable(ResearchModel):
    symbol: str
    items: list[dict[str, str | float | None]]


def _unavailable(exc: SourceError) -> AppError:
    if isinstance(exc, SourceRateLimitedError):
        return AppError(503, 50301, "个股资金流数据源暂时限流，请稍后重试")
    return AppError(503, 50300, "数据源暂不可用，请稍后重试")


@router.get("/sectors", response_model=MarketResponse[SectorList])
async def sectors() -> dict[str, Any]:
    try:
        return ok({"items": await insights.sectors()})
    except SourceError as exc:
        raise _unavailable(exc) from exc


@router.get("/sectors/{code}/history", response_model=MarketResponse[TrendList])
async def sector_history(code: str) -> dict[str, Any]:
    if re.fullmatch(r"BK[0-9]{4}", code) is None:
        raise AppError(400, 40000, "板块代码格式错误")
    try:
        return ok({"points": await insights.sector_prices(code)})
    except SourceError as exc:
        raise _unavailable(exc) from exc


@router.get("/{symbol}/fund-flow", response_model=MarketResponse[FlowData])
async def fund_flow(symbol: str, includeSector: bool = True) -> dict[str, Any]:
    if not is_symbol(symbol):
        raise AppError(400, 40000, "股票代码格式错误")
    try:
        return ok(await insights.fund_flow(symbol, include_sector=includeSector))
    except SourceError as exc:
        raise _unavailable(exc) from exc


@router.get("/{symbol}/research/{kind}", response_model=MarketResponse[ResearchTable])
async def research(
    symbol: str, kind: Literal["leaderboard", "margin", "financials"]
) -> dict[str, Any]:
    if not is_symbol(symbol):
        raise AppError(400, 40000, "股票代码格式错误")
    try:
        return ok(await insights.table(symbol, kind))
    except SourceError as exc:
        raise _unavailable(exc) from exc
