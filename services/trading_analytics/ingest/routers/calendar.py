from datetime import date as Date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from ingest.routers.deps import get_pool
from ingest.store import market

router = APIRouter(prefix="/internal/market")


class CalendarData(BaseModel):
    date: str
    exchange: str
    state: Literal["open", "closed", "unknown"]
    latestTradingDate: str | None


class CalendarResponse(BaseModel):
    code: int = 0
    msg: str = "ok"
    data: CalendarData


@router.get("/calendar", response_model=CalendarResponse)
async def calendar(
    request: Request,
    day: Annotated[Date, Query(alias="date")],
    exchange: Literal["SSE", "SZSE", "BSE"] = "SSE",
) -> dict[str, Any]:
    pool = get_pool(request)
    opened = await market.is_open_day(pool, day)
    latest = await market.last_trade_day_on_or_before(pool, day)
    return {
        "code": 0,
        "msg": "ok",
        "data": {
            "date": day.isoformat(),
            "exchange": exchange,
            "state": "unknown" if opened is None else "open" if opened else "closed",
            "latestTradingDate": latest.isoformat() if latest else None,
        },
    }
