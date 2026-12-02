from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict

from ingest.datasource import workspace as source
from ingest.datasource.errors import SourceError
from ingest.datasource.symbols import is_symbol
from ingest.routers.insights import SectorList
from ingest.routers.live_models import MarketResponse
from ingest.services.live import _cached
from shared.http import AppError, ok

router = APIRouter(prefix="/internal/market/workspace")
ChartPeriod = Literal["intraday", "day", "week", "month", "1m", "5m", "15m", "30m", "60m"]
BoardKind = Literal["industry", "concept"]


class ChartBar(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    date: str
    time: int | None
    open: float
    close: float
    high: float
    low: float
    volume: float
    amount: float
    average: float | None


class ChartData(BaseModel):
    symbol: str
    period: str
    bars: list[ChartBar]
    source: str


class PageData(BaseModel):
    items: list[dict[str, str | float | None]]
    total: int
    page: int
    pageSize: int


class MemberList(BaseModel):
    items: list[dict[str, str | float | None]]


class ProfileData(BaseModel):
    symbol: str
    name: str
    industry: str
    listedAt: str
    marketCap: float | None
    floatMarketCap: float | None
    shares: float | None
    floatShares: float | None


@router.get("/profiles/{symbol}", response_model=MarketResponse[ProfileData])
async def profile(symbol: str) -> dict[str, Any]:
    if not is_symbol(symbol):
        raise AppError(400, 40000, "股票代码无效")
    try:
        return ok(
            await _cached(f"workspace:profile:{symbol}", lambda: source.profile(symbol), ttl=3600)
        )
    except SourceError as exc:
        raise AppError(503, 50300, "公司资料暂不可用，请重试") from exc


@router.get("/charts/{symbol}", response_model=MarketResponse[ChartData])
async def chart(
    symbol: str, period: ChartPeriod = "intraday", index: bool = False
) -> dict[str, Any]:
    if (index and symbol not in source.INDEX_SYMBOLS) or (not index and not is_symbol(symbol)):
        raise AppError(400, 40000, "标的代码无效")
    try:
        return ok(
            await _cached(
                f"workspace:chart:{symbol}:{period}:{index}",
                lambda: source.chart(symbol, period, index=index),
                ttl=30 if period == "intraday" else 300,
            )
        )
    except SourceError as exc:
        raise AppError(503, 50300, "图表数据暂不可用，请重试") from exc


@router.get("/boards", response_model=MarketResponse[SectorList])
async def boards(kind: BoardKind = "industry") -> dict[str, Any]:
    try:
        return ok(
            {
                "items": await _cached(
                    f"workspace:boards:{kind}", lambda: source.boards(kind), ttl=300
                )
            }
        )
    except SourceError as exc:
        raise AppError(503, 50300, "板块数据暂不可用，请重试") from exc


@router.get("/boards/{kind}/{code}/members", response_model=MarketResponse[MemberList])
async def members(kind: BoardKind, code: str) -> dict[str, Any]:
    if not re.fullmatch(r"BK[0-9]{4}", code):
        raise AppError(400, 40000, "板块代码无效")
    try:
        return ok(
            {
                "items": await _cached(
                    f"workspace:members:{kind}:{code}", lambda: source.members(kind, code), ttl=300
                )
            }
        )
    except SourceError as exc:
        raise AppError(503, 50300, "成分股数据暂不可用，请重试") from exc


@router.get("/reports", response_model=MarketResponse[PageData])
async def reports(
    kind: Literal["stock", "industry"] = "stock",
    symbol: str | None = None,
    page: Annotated[int, Query(ge=1, le=100)] = 1,
    pageSize: Annotated[int, Query(ge=1, le=200)] = 20,
    q: Annotated[str, Query(max_length=64)] = "",
) -> dict[str, Any]:
    if symbol and not is_symbol(symbol):
        raise AppError(400, 40000, "股票代码无效")
    try:
        return ok(
            await _cached(
                f"workspace:reports:{kind}:{symbol}:{page}:{pageSize}:{q}",
                lambda: source.reports(kind, page, pageSize, symbol, q),
                ttl=900,
            )
        )
    except SourceError as exc:
        raise AppError(503, 50300, "研报数据暂不可用，请重试") from exc


@router.get("/ipos", response_model=MarketResponse[PageData])
async def ipos(
    page: Annotated[int, Query(ge=1, le=100)] = 1,
    pageSize: Annotated[int, Query(ge=1, le=200)] = 20,
) -> dict[str, Any]:
    try:
        return ok(
            await _cached(
                f"workspace:ipos:{page}:{pageSize}", lambda: source.ipos(page, pageSize), ttl=900
            )
        )
    except SourceError as exc:
        raise AppError(503, 50300, "新股日历暂不可用，请重试") from exc
