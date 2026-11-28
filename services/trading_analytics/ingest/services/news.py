from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from ingest.datasource import news
from ingest.datasource.fetch import call_with_retry

T = TypeVar("T")

# 东方财富会限流。新闻与人气榜变化较快，但同一标的在 15 分钟内重复拉取没有意义。
CACHE_TTL_SECONDS = 15 * 60
# 缓存只保存成功结果。失败不缓存，避免把一次超时放大成 15 分钟的空结果。
_MAX_ENTRIES = 512


@dataclass(frozen=True)
class _Entry:
    expires_at: float
    value: object


class _TTLCache:
    def __init__(self, ttl: float, max_entries: int) -> None:
        self._ttl = ttl
        self._max = max_entries
        self._lock = threading.Lock()
        self._data: dict[str, _Entry] = {}

    def get(self, key: str) -> object | None:
        now = time.monotonic()
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            if entry.expires_at <= now:
                del self._data[key]
                return None
            return entry.value

    def put(self, key: str, value: object) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._data) >= self._max:
                # 删除已过期项；仍然超出则清空最旧的一半。
                expired = [k for k, e in self._data.items() if e.expires_at <= now]
                for k in expired:
                    del self._data[k]
                if len(self._data) >= self._max:
                    for k in list(self._data)[: self._max // 2]:
                        del self._data[k]
            self._data[key] = _Entry(expires_at=now + self._ttl, value=value)


_cache = _TTLCache(CACHE_TTL_SECONDS, _MAX_ENTRIES)


async def _cached(key: str, fetch: Callable[[], T], label: str) -> T:
    # 缓存值是列表，永远不为 None，因此用 None 表示未命中是安全的。
    hit = _cache.get(key)
    if hit is not None:
        return hit  # type: ignore[return-value]
    value = await call_with_retry(fetch, label=label)
    _cache.put(key, value)
    return value


async def stock_news(symbol: str, limit: int) -> list[news.NewsItem]:
    key = f"news:{symbol}:{limit}"
    return await _cached(key, lambda: news.stock_news(symbol, limit), f"news {symbol}")


async def hot_stocks(limit: int) -> list[news.HotStock]:
    key = f"hot:{limit}"
    return await _cached(key, lambda: news.hot_stocks(limit), "hot rank")
