from datetime import date as Date
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from ingest.routers.deps import get_pool
from ingest.services.screening import screen
from shared.http import AppError
from shared.strategy_rules import Definition

router = APIRouter(prefix="/internal/market")


class ScreenRequest(BaseModel):
    definition: Definition
    date: Date


class ScreenResponse(BaseModel):
    code: int = 0
    msg: str = "ok"
    data: dict[str, Any]


@router.post("/screen", response_model=ScreenResponse)
async def screen_strategy(request: Request, body: ScreenRequest) -> dict[str, Any]:
    if body.definition.universe.type != "market":
        raise AppError(400, 40000, "此接口仅用于全市场筛选")
    return {
        "code": 0,
        "msg": "ok",
        "data": await screen(get_pool(request), body.definition, body.date),
    }
