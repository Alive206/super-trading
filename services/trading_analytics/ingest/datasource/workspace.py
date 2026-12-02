"""Bounded, read-only data for the market and research workspaces."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Literal

import akshare as ak
import httpx

from ingest.datasource.errors import SourceError
from ingest.datasource.live import number
from ingest.datasource.symbols import to_symbol
from ingest.timeutil import TZ, today_shanghai

INDEX_SYMBOLS = {"000001.SH", "399001.SZ", "399006.SZ"}
PERIODS = {"day": "daily", "week": "weekly", "month": "monthly"}


def chart(symbol: str, period: str, *, index: bool = False) -> dict[str, Any]:
    code = symbol.split(".")[0]
    end = today_shanghai()
    try:
        if index:
            secid = f"{1 if symbol.endswith('.SH') else 0}.{code}"
            if period == "intraday":
                response = httpx.get(
                    "https://push2his.eastmoney.com/api/qt/stock/trends2/get",
                    params={
                        "secid": secid,
                        "fields1": "f1,f2,f3,f4,f5,f6,f7,f8",
                        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
                        "ndays": 1,
                        "iscr": 0,
                    },
                    timeout=7,
                )
                response.raise_for_status()
                data = response.json().get("data")
                if not isinstance(data, dict):
                    raise SourceError("empty index response")
                rows = [
                    dict(
                        zip(
                            ["时间", "开盘", "收盘", "最高", "最低", "成交量", "成交额", "均价"],
                            row.split(","),
                            strict=True,
                        )
                    )
                    for row in data.get("trends", [])
                ]
            else:
                response = httpx.get(
                    "https://push2his.eastmoney.com/api/qt/stock/kline/get",
                    params={
                        "secid": secid,
                        "fields1": "f1,f2,f3,f4,f5,f6",
                        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
                        "klt": (
                            {"day": 101, "week": 102, "month": 103}[period]
                            if period in PERIODS
                            else int(period.removesuffix("m"))
                        ),
                        "fqt": 0,
                        "beg": (end - timedelta(days=1600)).strftime("%Y%m%d"),
                        "end": "20500101",
                        "lmt": 500,
                    },
                    timeout=7,
                )
                response.raise_for_status()
                data = response.json().get("data")
                if not isinstance(data, dict):
                    raise SourceError("empty index response")
                rows = [
                    dict(
                        zip(
                            [
                                "日期",
                                "开盘",
                                "收盘",
                                "最高",
                                "最低",
                                "成交量",
                                "成交额",
                                "振幅",
                                "涨跌幅",
                                "涨跌额",
                                "换手率",
                            ],
                            row.split(","),
                            strict=True,
                        )
                    )
                    for row in data.get("klines", [])
                ]
        elif period in PERIODS:
            kwargs = {
                "symbol": code,
                "period": PERIODS[period],
                "start_date": (end - timedelta(days=1600)).strftime("%Y%m%d"),
                "end_date": end.strftime("%Y%m%d"),
            }
            frame = (
                ak.index_zh_a_hist(**kwargs) if index else ak.stock_zh_a_hist(**kwargs, adjust="")
            )
            rows = frame.to_dict("records")
        else:
            minutes = "1" if period == "intraday" else period.removesuffix("m")
            frame = (
                ak.index_zh_a_hist_min_em(symbol=code, period=minutes)
                if index
                else ak.stock_zh_a_hist_min_em(symbol=code, period=minutes, adjust="")
            )
            rows = frame.to_dict("records")
        bars: dict[str, dict[str, Any]] = {}
        for row in rows:
            close = number(row.get("收盘"))
            if close is None or close <= 0:
                continue
            raw_date = str(row.get("时间", row.get("日期")))
            local = datetime.fromisoformat(raw_date).replace(tzinfo=TZ)
            volume, amount = number(row.get("成交量")), number(row.get("成交额"))
            if volume is None or amount is None or volume < 0 or amount < 0:
                continue
            bars[raw_date] = {
                "date": local.date().isoformat(),
                "time": int(local.timestamp() * 1000) if period not in PERIODS else None,
                "open": number(row.get("开盘")) or close,
                "close": close,
                "high": number(row.get("最高")) or close,
                "low": number(row.get("最低")) or close,
                "volume": volume * 100,
                "amount": amount,
                "average": number(row.get("均价")),
            }
        values = [bars[key] for key in sorted(bars)]
        if period == "intraday" and values:
            latest = values[-1]["date"]
            values = [row for row in values if row["date"] == latest]
        return {
            "symbol": symbol,
            "period": period,
            "bars": values[-500:],
            "source": "akshare/eastmoney",
        }
    except Exception as exc:
        raise SourceError("chart source unavailable") from exc


def boards(kind: Literal["industry", "concept"]) -> list[dict[str, Any]]:
    try:
        frame = (
            ak.stock_board_industry_name_em()
            if kind == "industry"
            else ak.stock_board_concept_name_em()
        )
        return sorted(
            [
                {
                    "code": str(row["板块代码"]),
                    "name": str(row["板块名称"]),
                    "price": number(row.get("最新价")),
                    "changePct": change,
                }
                for row in frame.to_dict("records")
                if (change := number(row.get("涨跌幅"))) is not None
            ],
            key=lambda row: float(str(row["changePct"])),
            reverse=True,
        )
    except Exception as exc:
        raise SourceError("board source unavailable") from exc


def members(kind: Literal["industry", "concept"], code: str) -> list[dict[str, Any]]:
    try:
        frame = (
            ak.stock_board_industry_cons_em(symbol=code)
            if kind == "industry"
            else ak.stock_board_concept_cons_em(symbol=code)
        )
        return [
            {
                "symbol": symbol,
                "name": str(row["名称"]),
                "price": number(row.get("最新价")),
                "changePct": number(row.get("涨跌幅")),
                "volume": (number(row.get("成交量")) or 0) * 100,
            }
            for row in frame.to_dict("records")
            if (symbol := to_symbol(str(row["代码"]).zfill(6))) is not None
        ][:200]
    except Exception as exc:
        raise SourceError("board members unavailable") from exc


def reports(kind: str, page: int, page_size: int, symbol: str | None, query: str) -> dict[str, Any]:
    try:
        end = today_shanghai()
        params: dict[str, str | int] = {
            "industryCode": "*",
            "industry": "*",
            "rating": "*",
            "ratingChange": "*",
            "beginTime": (end - timedelta(days=730)).isoformat(),
            "endTime": end.isoformat(),
            "pageSize": page_size,
            "pageNo": page,
            "qType": "1" if kind == "industry" else "0",
            "code": symbol.split(".")[0] if symbol else "",
            "orgCode": "",
            "fields": "",
        }
        # Search is passed as a plain query parameter; never interpolate it into server filters.
        if query:
            params["search"] = query
        response = httpx.get(
            "https://reportapi.eastmoney.com/report/list", params=params, timeout=7
        )
        response.raise_for_status()
        payload = response.json()
        items = []
        for row in payload.get("data", []):
            info = str(row.get("infoCode", ""))
            if not info.isalnum():
                continue
            items.append(
                {
                    "id": info,
                    "title": str(row.get("title", "")),
                    "institution": str(row.get("orgSName") or row.get("orgName") or ""),
                    "date": str(row.get("publishDate", ""))[:10],
                    "symbol": to_symbol(str(row.get("stockCode", ""))),
                    "stockName": str(row.get("stockName") or ""),
                    "industry": str(row.get("industryName") or row.get("indvInduName") or ""),
                    "rating": str(row.get("emRatingName") or ""),
                    "url": f"https://pdf.dfcfw.com/pdf/H3_{info}_1.pdf",
                }
            )
        return {
            "items": items,
            "total": int(payload.get("hits") or len(items)),
            "page": page,
            "pageSize": page_size,
        }
    except Exception as exc:
        raise SourceError("research reports unavailable") from exc


def profile(symbol: str) -> dict[str, Any]:
    try:
        frame = ak.stock_individual_info_em(symbol=symbol.split(".")[0])
        values = dict(zip(frame["item"], frame["value"], strict=True))
        return {
            "symbol": symbol,
            "name": str(values.get("股票简称") or ""),
            "industry": str(values.get("行业") or ""),
            "listedAt": str(values.get("上市时间") or ""),
            "marketCap": number(values.get("总市值")),
            "floatMarketCap": number(values.get("流通市值")),
            "shares": number(values.get("总股本")),
            "floatShares": number(values.get("流通股")),
        }
    except Exception as exc:
        raise SourceError("company profile unavailable") from exc


def ipos(page: int, page_size: int) -> dict[str, Any]:
    """IPO calendar information only; this project has no subscription or trading action."""
    try:
        response = httpx.get(
            "https://datacenter-web.eastmoney.com/api/data/v1/get",
            params={
                "reportName": "RPTA_APP_IPOAPPLY",
                "columns": "ALL",
                "sortColumns": "APPLY_DATE",
                "sortTypes": "-1",
                "pageSize": page_size,
                "pageNumber": page,
                "source": "WEB",
                "client": "WEB",
            },
            timeout=7,
        )
        response.raise_for_status()
        result = response.json().get("result")
        if not isinstance(result, dict):
            raise SourceError("invalid IPO response")
        items = [
            {
                "code": str(r.get("SECURITY_CODE", "")),
                "name": str(r.get("SECURITY_NAME") or r.get("SECURITY_NAME_ABBR") or ""),
                "date": str(r.get("APPLY_DATE") or "")[:10],
                "listDate": str(r.get("LISTING_DATE") or "")[:10],
                "issuePrice": number(r.get("ISSUE_PRICE")),
            }
            for r in result.get("data", [])
        ]
        return {
            "items": items,
            "total": int(result.get("count") or 0),
            "page": page,
            "pageSize": page_size,
        }
    except Exception as exc:
        raise SourceError("IPO calendar unavailable") from exc
