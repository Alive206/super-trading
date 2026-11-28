from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import akshare as ak

from ingest.datasource.akshare_src import _rows, _silent
from ingest.datasource.errors import SourceError
from ingest.datasource.symbols import is_symbol, to_symbol

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class NewsItem:
    """One news article. published_at is the source's local (Asia/Shanghai) timestamp, naive."""

    title: str
    summary: str
    published_at: datetime
    source: str
    url: str


@dataclass(frozen=True)
class HotStock:
    rank: int
    symbol: str
    name: str
    last_price: float
    change_pct: float


def _parse_time(value: object) -> datetime:
    text = str(value).strip()
    return datetime.fromisoformat(text)


def _to_float(value: object) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0


def stock_news(symbol: str, limit: int) -> list[NewsItem]:
    """个股新闻（东方财富）。按列位置读取，因为东方财富的列名是中文且可能变化。

    列顺序：关键词、新闻标题、新闻内容、发布时间、文章来源、新闻链接。
    """
    code = symbol.split(".")[0]
    try:
        frame: Any = _silent(ak.stock_news_em, symbol=code)
        items = [
            NewsItem(
                title=str(v[1]).strip(),
                summary=str(v[2]).strip(),
                published_at=_parse_time(v[3]),
                source=str(v[4]).strip(),
                url=str(v[5]).strip(),
            )
            for v in _rows(frame)
        ]
    except Exception as exc:
        raise SourceError(f"eastmoney stock news {symbol} failed: {exc}") from exc
    items.sort(key=lambda n: n.published_at, reverse=True)
    return items[:limit]


def hot_stocks(limit: int) -> list[HotStock]:
    """人气榜（东方财富）。代码形如 SH600410，转换为系统标的格式 600410.SH。

    列顺序：当前排名、代码、股票名称、最新价、涨跌额、涨跌幅。
    非 A 股代码的行被忽略。
    """
    try:
        frame: Any = _silent(ak.stock_hot_rank_em)
        out: list[HotStock] = []
        for v in _rows(frame):
            raw = str(v[1]).strip()
            code = raw[2:] if raw[:2] in ("SH", "SZ", "BJ") else raw
            symbol = to_symbol(code)
            if symbol is None or not is_symbol(symbol):
                continue
            out.append(
                HotStock(
                    rank=int(v[0]),
                    symbol=symbol,
                    name=str(v[2]).strip(),
                    last_price=_to_float(v[3]),
                    change_pct=_to_float(v[5]),
                )
            )
    except Exception as exc:
        raise SourceError(f"eastmoney hot rank failed: {exc}") from exc
    if not out:
        raise SourceError("eastmoney hot rank returned no A-share rows")
    return out[:limit]
