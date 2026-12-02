from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request

from ingest.datasource.errors import SourceError
from ingest.datasource.symbols import is_symbol
from ingest.domain import Adjust, Period
from ingest.routers.deps import get_pool
from ingest.routers.live_models import IndexList, IntradayData, MarketResponse, QuoteData
from ingest.services import bar_cache, live, sync
from ingest.store import market
from shared.http import CODE_BAD_REQUEST, CODE_CONFLICT, CODE_NOT_FOUND, AppError, ok

router = APIRouter(prefix="/internal/market/stocks")


@router.get("/indices", response_model=MarketResponse[IndexList])
async def indices() -> dict[str, Any]:
    try:
        return ok({"items": await live.indices()})
    except SourceError as exc:
        raise AppError(503, 50300, "指数数据源暂不可用，请稍后重试") from exc


@router.get("/{symbol}/intraday", response_model=MarketResponse[IntradayData])
async def intraday(
    symbol: str, trade_date: Annotated[date | None, Query(alias="date")] = None
) -> dict[str, Any]:
    _require_symbol(symbol)
    try:
        return ok(await live.intraday(symbol, trade_date))
    except SourceError as exc:
        raise AppError(503, 50300, "分时数据源暂不可用，请稍后重试") from exc


@router.get("/{symbol}/quote", response_model=MarketResponse[QuoteData])
async def quote(symbol: str) -> dict[str, Any]:
    _require_symbol(symbol)
    try:
        return ok(await live.quote(symbol))
    except SourceError as exc:
        raise AppError(503, 50300, "行情数据源暂不可用，请稍后重试") from exc


def _require_symbol(symbol: str) -> None:
    if not is_symbol(symbol):
        raise AppError(400, CODE_BAD_REQUEST, "股票代码格式错误")


@router.get("/search")
async def search(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=32)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> dict[str, Any]:
    term = q.strip()
    if not term:
        return ok({"items": []})
    hits = await market.search_stocks(get_pool(request), term, limit)
    items = [
        {
            "symbol": hit.symbol,
            "name": hit.name,
            "exchange": hit.exchange,
            "pinyinAbbr": hit.pinyin_abbr,
        }
        for hit in hits
    ]
    return ok({"items": items})


@router.post("/{symbol}/sync")
async def sync_one(request: Request, symbol: str) -> dict[str, Any]:
    _require_symbol(symbol)
    try:
        counts = await sync.sync_symbol(get_pool(request), symbol, "single_sync")
    except sync.SymbolNotFoundError as exc:
        raise AppError(404, CODE_NOT_FOUND, "股票不存在") from exc
    except sync.SymbolBusyError as exc:
        raise AppError(409, CODE_CONFLICT, "该股票正在同步，请稍后再试") from exc
    return ok(
        {
            "symbol": symbol,
            "fetched": counts.fetched,
            "written": counts.written,
            "dropped": counts.dropped,
        }
    )


@router.get("/{symbol}/bars")
async def bars(
    request: Request,
    symbol: str,
    period: Period = "day",
    adjust: Adjust = "qfq",
    limit: Annotated[int, Query(ge=1, le=2000)] = 500,
    before: date | None = None,
) -> dict[str, Any]:
    _require_symbol(symbol)
    pool = get_pool(request)
    if not await market.symbol_exists(pool, symbol):
        raise AppError(404, CODE_NOT_FOUND, "股票不存在")
    try:
        return ok(await bar_cache.bars(pool, symbol, period, adjust, limit, before))
    except SourceError as exc:
        raise AppError(503, 50300, "历史行情暂不可用，请稍后重试") from exc
