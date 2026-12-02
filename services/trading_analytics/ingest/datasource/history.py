"""Bounded Tencent history pages: dates/OHLC, lots -> shares, 10k yuan -> yuan."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from ingest.datasource.errors import SourceError
from ingest.datasource.models import RawBar
from ingest.datasource.public_live import _get
from ingest.datasource.symbols import sina_code
from ingest.domain import Period


def _payload(text: str) -> dict[str, Any]:
    raw = text.split("=", 1)[1] if "=" in text and not text.lstrip().startswith("{") else text
    data = json.loads(raw.rstrip(";\n "))
    if not isinstance(data, dict) or data.get("code") != 0:
        raise SourceError("history provider rejected request")
    return data


def first_date(symbol: str) -> date:
    try:
        response = _get(
            "https://web.ifzq.gtimg.cn/other/klineweb/klineWeb/weekTrends",
            params={"code": sina_code(symbol), "type": "qfq", "_var": "trend_qfq"},
        )
        rows = _payload(response.text).get("data")
        if not isinstance(rows, list) or not rows:
            raise SourceError("history start unavailable")
        return min(date.fromisoformat(str(row[0])) for row in rows)
    except SourceError:
        raise
    except Exception as exc:
        raise SourceError("invalid history start") from exc


def page(symbol: str, period: Period, start: date, end: date) -> list[RawBar]:
    try:
        response = _get(
            "https://web.ifzq.gtimg.cn/appstock/app/newfqkline/get",
            params={
                "param": f"{sina_code(symbol)},{period},{start},{end},640,",
                "_var": "kline_page",
            },
        )
        data = _payload(response.text)["data"][sina_code(symbol)]
        if period not in data or not isinstance(data[period], list):
            raise SourceError("history series missing")
        rows = []
        for row in data[period]:
            day = date.fromisoformat(str(row[0]))
            if start <= day <= end:
                if len(row) < 9:
                    raise SourceError("history amount missing")
                rows.append(
                    RawBar(
                        day,
                        float(row[1]),
                        float(row[3]),
                        float(row[4]),
                        float(row[2]),
                        float(row[5]) * 100,
                        float(row[8]) * 10000,
                    )
                )
        return rows
    except SourceError:
        raise
    except Exception as exc:
        raise SourceError("invalid history page") from exc
