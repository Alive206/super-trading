"""HTTP contracts for intraday prices and snapshots. Timestamps are Unix milliseconds."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class MarketResponse(BaseModel, Generic[T]):
    code: int = 0
    msg: str = "ok"
    data: T


class MinutePoint(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    time: int
    price: float = Field(gt=0)
    average: float | None
    volume: float = Field(ge=0)
    amount: float = Field(ge=0)


class IntradayData(BaseModel):
    symbol: str
    date: str | None
    availableDates: list[str]
    points: list[MinutePoint]
    source: str


class DepthLevel(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    level: int = Field(ge=1, le=5)
    price: float | None
    volume: float | None


class QuoteData(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    symbol: str
    price: float | None
    previousClose: float | None
    open: float | None
    high: float | None
    low: float | None
    change: float | None
    changePct: float | None
    volume: float | None
    amount: float | None
    bids: list[DepthLevel]
    asks: list[DepthLevel]
    fetchedAt: int
    source: str
    average: float | None = None
    turnoverRate: float | None = None
    volumeRatio: float | None = None
    pe: float | None = None
    marketCap: float | None = None
    floatMarketCap: float | None = None


class IndexData(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    symbol: str
    name: str
    price: float | None
    changePct: float | None


class IndexList(BaseModel):
    items: list[IndexData]
