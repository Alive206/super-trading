"""Read-only market research adapters. Monetary values are yuan, not ten-thousand yuan."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import akshare as ak

from ingest.datasource.errors import SourceError, SourceRateLimitedError
from ingest.datasource.live import number
from ingest.datasource.symbols import split_symbol
from ingest.timeutil import today_shanghai


def day(value: object) -> str:
    return date.fromisoformat(str(value)[:10]).isoformat()


def sectors() -> list[dict[str, Any]]:
    try:
        frame = ak.stock_board_industry_name_em()
        items = [
            {
                "code": str(row["板块代码"]),
                "name": str(row["板块名称"]),
                "changePct": change,
                "price": number(row.get("最新价")),
            }
            for row in frame.to_dict("records")
            if (change := number(row.get("涨跌幅"))) is not None
        ]
        if not items:
            raise SourceError("empty sectors")
        return sorted(items, key=lambda item: item["changePct"], reverse=True)
    except Exception as exc:
        raise SourceError("industry sectors unavailable") from exc


def sector_prices(code: str) -> list[dict[str, Any]]:
    try:
        end = today_shanghai()
        frame = ak.stock_board_industry_hist_em(
            symbol=code,
            start_date=(end - timedelta(days=45)).strftime("%Y%m%d"),
            end_date=end.strftime("%Y%m%d"),
            period="日k",
            adjust="",
        )
        return sorted(
            [
                {"date": day(row["日期"]), "value": value}
                for row in frame.to_dict("records")
                if (value := number(row.get("收盘"))) is not None
            ],
            key=lambda item: str(item["date"]),
        )[-20:]
    except Exception as exc:
        raise SourceError("sector history unavailable") from exc


def stock_flows(symbol: str) -> list[dict[str, Any]]:
    try:
        code, exchange = split_symbol(symbol)
        frame = ak.stock_individual_fund_flow(stock=code, market=exchange.lower())
        by_date = {
            day(row["日期"]): {
                "date": day(row["日期"]),
                "value": value,
                "ratio": number(row.get("主力净流入-净占比")),
            }
            for row in frame.to_dict("records")
            if (value := number(row.get("主力净流入-净额"))) is not None
        }
        if not by_date:
            raise SourceError("empty stock fund flow")
        return [by_date[key] for key in sorted(by_date)][-60:]
    except Exception as exc:
        if type(exc).__name__ in {"Push2RateLimitError", "RateLimitError"}:
            raise SourceRateLimitedError("stock fund flow rate limited") from exc
        raise SourceError("stock fund flow unavailable") from exc


def sector_flow_ranks() -> list[dict[str, Any]]:
    try:
        frame = ak.stock_sector_fund_flow_rank(indicator="今日", sector_type="行业资金流")
        return [
            {
                "name": str(row["名称"]),
                "netAmount": number(row.get("今日主力净流入-净额")),
                "netRatio": number(row.get("今日主力净流入-净占比")),
                "changePct": number(row.get("今日涨跌幅")),
            }
            for row in frame.to_dict("records")
        ]
    except Exception as exc:
        raise SourceError("sector fund flow unavailable") from exc


def industry(symbol: str) -> str | None:
    try:
        frame = ak.stock_individual_info_em(symbol=split_symbol(symbol)[0])
        value = dict(zip(frame["item"], frame["value"], strict=True)).get("行业")
        return str(value) if value and str(value) not in {"-", "nan", "None"} else None
    except Exception as exc:
        raise SourceError("stock industry unavailable") from exc


def sector_flow_history(name: str) -> list[dict[str, Any]]:
    try:
        frame = ak.stock_sector_fund_flow_hist(symbol=name)
        return sorted(
            [
                {"date": day(row["日期"]), "value": value}
                for row in frame.to_dict("records")
                if (value := number(row.get("主力净流入-净额"))) is not None
            ],
            key=lambda item: str(item["date"]),
        )[-20:]
    except Exception as exc:
        raise SourceError("industry fund history unavailable") from exc


def leaderboard() -> list[dict[str, Any]]:
    try:
        end = today_shanghai()
        frame = ak.stock_lhb_detail_em(
            start_date=(end - timedelta(days=30)).strftime("%Y%m%d"),
            end_date=end.strftime("%Y%m%d"),
        )
        return [
            {
                "code": str(row["代码"]).zfill(6),
                "date": day(row["上榜日"]),
                "netAmount": number(row.get("龙虎榜净买额")),
                "buyAmount": number(row.get("龙虎榜买入额")),
                "sellAmount": number(row.get("龙虎榜卖出额")),
                "reason": str(row.get("上榜原因", "")),
            }
            for row in frame.to_dict("records")
        ]
    except Exception as exc:
        raise SourceError("leaderboard unavailable") from exc


def margin(exchange: str, trade_date: str) -> list[dict[str, Any]]:
    try:
        function = {
            "SH": ak.stock_margin_detail_sse,
            "SZ": ak.stock_margin_detail_szse,
            "BJ": ak.stock_margin_detail_bse,
        }[exchange]
        frame = function(date=trade_date.replace("-", ""))
        code_key = "标的证券代码" if exchange == "SH" else "证券代码"
        return [
            {
                "code": str(row[code_key]).zfill(6),
                "date": trade_date,
                "financingBalance": number(row.get("融资余额")),
                "financingBuy": number(row.get("融资买入额")),
                "securitiesBalance": number(row.get("融券余量")),
                "securitiesSell": number(row.get("融券卖出量")),
            }
            for row in frame.to_dict("records")
        ]
    except Exception as exc:
        raise SourceError("margin disclosure unavailable") from exc


def financials(symbol: str) -> list[dict[str, Any]]:
    try:
        frame = ak.stock_financial_abstract_ths(
            symbol=split_symbol(symbol)[0], indicator="按报告期"
        )
        # Keep source units (元/万/亿/%) in the display strings; never guess or rescale them.
        fields = {
            "revenue": "营业总收入",
            "profit": "净利润",
            "eps": "基本每股收益",
            "roe": "净资产收益率",
            "revenueGrowth": "营业总收入同比增长率",
        }
        return sorted(
            [
                {
                    "date": day(row["报告期"]),
                    **{
                        key: str(row[label])
                        if row.get(label) is not None
                        and str(row[label]) not in {"nan", "None", "--"}
                        else None
                        for key, label in fields.items()
                    },
                }
                for row in frame.to_dict("records")
            ],
            key=lambda item: str(item["date"]),
            reverse=True,
        )[:8]
    except Exception as exc:
        raise SourceError("financial disclosures unavailable") from exc
