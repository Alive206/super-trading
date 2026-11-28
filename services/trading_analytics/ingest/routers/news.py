from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from ingest.datasource.errors import SourceError
from ingest.datasource.symbols import is_symbol
from ingest.services import news
from shared.http import CODE_BAD_REQUEST, AppError, ok

router = APIRouter(prefix="/internal/market/news")

CODE_UNAVAILABLE = 50300
MAX_LIMIT = 50


def _unavailable(exc: SourceError) -> AppError:
    # 数据源失败时明确返回不可用，不返回空列表，避免调用方把故障当成“没有新闻”。
    return AppError(503, CODE_UNAVAILABLE, f"新闻数据源暂不可用：{exc}")


@router.get("/stocks/{symbol}")
async def stock_news(
    symbol: str,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 20,
) -> dict[str, Any]:
    if not is_symbol(symbol):
        raise AppError(400, CODE_BAD_REQUEST, "股票代码格式错误")
    try:
        items = await news.stock_news(symbol, limit)
    except SourceError as exc:
        raise _unavailable(exc) from exc
    return ok(
        {
            "symbol": symbol,
            "items": [
                {
                    "title": n.title,
                    "summary": n.summary,
                    "publishedAt": n.published_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "source": n.source,
                    "url": n.url,
                }
                for n in items
            ],
        }
    )


@router.get("/hot")
async def hot(
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 20,
) -> dict[str, Any]:
    try:
        stocks = await news.hot_stocks(limit)
    except SourceError as exc:
        raise _unavailable(exc) from exc
    return ok(
        {
            "items": [
                {
                    "rank": s.rank,
                    "symbol": s.symbol,
                    "name": s.name,
                    "lastPrice": s.last_price,
                    "changePct": s.change_pct,
                }
                for s in stocks
            ],
        }
    )
