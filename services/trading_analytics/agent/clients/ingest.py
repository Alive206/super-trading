"""Client for the ingest service's market and news endpoints."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import quote

from agent.clients.base import ServiceClient
from agent.tools.indicators import Bar


@dataclass(frozen=True)
class NewsRecord:
    title: str
    summary: str
    published_at: str  # "YYYY-MM-DD HH:MM:SS", local (Asia/Shanghai)
    source: str
    url: str


@dataclass(frozen=True)
class HotRecord:
    rank: int
    symbol: str
    name: str
    last_price: float
    change_pct: float


def _headers(request_id: str) -> dict[str, str]:
    return {"X-Request-Id": request_id} if request_id else {}


def _items(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    value = data.get("items", data.get("bars"))
    return list(value) if isinstance(value, list) else []


class IngestClient:
    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def calendar(self, day: str, request_id: str) -> dict[str, Any]:
        data = await self._client.get(
            "/internal/market/calendar", params={"date": day}, headers=_headers(request_id)
        )
        if not isinstance(data, dict):
            raise ValueError("invalid calendar")
        return data

    async def search(self, query: str, request_id: str) -> list[dict[str, Any]]:
        data = await self._client.get(
            "/internal/market/stocks/search",
            params={"q": query, "limit": 10},
            headers=_headers(request_id),
        )
        return _items(data)

    async def overview(self, kind: str, request_id: str) -> dict[str, Any]:
        if kind not in {"indices", "sectors"}:
            raise ValueError("unknown market overview")
        data = await self._client.get(
            f"/internal/market/stocks/{kind}",
            headers=_headers(request_id),
        )
        if not isinstance(data, dict):
            raise ValueError("invalid market overview")
        return data

    async def screen(self, definition: dict[str, Any], day: str, request_id: str) -> dict[str, Any]:
        data = await self._client.post(
            "/internal/market/screen",
            body={"definition": definition, "date": day},
            headers=_headers(request_id),
        )
        if not isinstance(data, dict):
            raise ValueError("invalid market screening response")
        return data

    async def running_jobs(self, request_id: str) -> list[str]:
        data = await self._client.get("/internal/jobs", headers=_headers(request_id))
        if not isinstance(data, dict) or not isinstance(data.get("running"), list):
            raise ValueError("invalid ingest job status")
        return [str(job) for job in data["running"]]

    async def ensure_backfill(self, request_id: str) -> dict[str, Any]:
        data = await self._client.post(
            "/internal/jobs/backfill/ensure", body={}, headers=_headers(request_id)
        )
        if not isinstance(data, dict):
            raise ValueError("invalid ingest backfill response")
        return data

    async def bars(
        self, symbol: str, limit: int, request_id: str, adjust: str = "qfq"
    ) -> list[Bar]:
        """Daily forward-adjusted bars, oldest first."""
        data = await self._client.get(
            f"/internal/market/stocks/{quote(symbol)}/bars",
            params={"period": "day", "adjust": adjust, "limit": limit},
            headers=_headers(request_id),
        )
        bars = [
            Bar(
                trade_date=date.fromisoformat(str(b["date"])),
                open=float(b["open"]),
                high=float(b["high"]),
                low=float(b["low"]),
                close=float(b["close"]),
                volume=float(b["volume"]),
                amount=float(b["amount"]) if b.get("amount") is not None else None,
                adjusted=bool(data.get("adjusted", False)),
            )
            for b in _items_of(data, "bars")
        ]
        bars.sort(key=lambda b: b.trade_date)
        return bars

    async def snapshot(self, symbol: str, kind: str, request_id: str) -> dict[str, Any]:
        paths = {
            "quote": "quote",
            "intraday": "intraday",
            "flows": "fund-flow",
            "financials": "research/financials",
        }
        data = await self._client.get(
            f"/internal/market/stocks/{quote(symbol)}/{paths[kind]}",
            **({"params": {"includeSector": "false"}} if kind == "flows" else {}),
            headers=_headers(request_id),
        )
        if not isinstance(data, dict):
            raise ValueError("invalid market snapshot")
        return data

    async def stock_news(self, symbol: str, limit: int, request_id: str) -> list[NewsRecord]:
        data = await self._client.get(
            f"/internal/market/news/stocks/{quote(symbol)}",
            params={"limit": limit},
            headers=_headers(request_id),
        )
        return [
            NewsRecord(
                title=str(n["title"]),
                summary=str(n["summary"]),
                published_at=str(n["publishedAt"]),
                source=str(n["source"]),
                url=str(n["url"]),
            )
            for n in _items(data)
        ]

    async def hot(self, limit: int, request_id: str) -> list[HotRecord]:
        data = await self._client.get(
            "/internal/market/news/hot",
            params={"limit": limit},
            headers=_headers(request_id),
        )
        return [
            HotRecord(
                rank=int(h["rank"]),
                symbol=str(h["symbol"]),
                name=str(h["name"]),
                last_price=float(h["lastPrice"]),
                change_pct=float(h["changePct"]),
            )
            for h in _items(data)
        ]


def _items_of(data: Any, key: str) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        return []
    return list(data[key])
