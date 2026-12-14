"""Bounded tool execution with normalized, citable observations."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from dataclasses import asdict
from datetime import date
from typing import Any

from pydantic import ValidationError

from agent.clients.base import UpstreamError
from agent.graph import rules
from agent.graph.events import trace
from agent.graph.runtime import RunContext
from agent.tools import evidence as observations
from agent.tools.registry import TOOLS, TechnicalArgs
from shared.timeouts import MARKET_QUERY_SECONDS


def public(value: Any, ctx: RunContext) -> Any:
    """Sanitize every string before it can enter events, messages or checkpoints."""
    if isinstance(value, str):
        return ctx.clean(value)
    if isinstance(value, dict):
        return {ctx.clean(str(key)): public(item, ctx) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [public(item, ctx) for item in value]
    if isinstance(value, date):
        return value.isoformat()
    return value


def evidence_dict(item: rules.Evidence, symbol: str | None = None) -> dict[str, Any]:
    return {
        **asdict(item),
        "published": item.published.isoformat() if item.published else None,
        "symbol": symbol,
    }


async def dispatch(
    name: str, args: dict[str, Any], ctx: RunContext, call_id: str
) -> dict[str, Any]:
    ingest, rid = ctx.ingest, ctx.request_id
    symbol = args.get("symbol", "")
    result: dict[str, Any] = {"evidence": [], "facts": [], "missing": []}
    if name == "search_symbols":
        items = await ingest.search(args["query"], rid)
        result["facts"] = items[:10]
        result["discovered"] = [items[0]["symbol"]] if len(items) == 1 else []
        if len(items) > 1:
            result["missing"] = ["搜索得到多个候选，请澄清名称或提供精确代码后继续"]
    elif name == "get_watchlist":
        symbols = await ctx.user.watchlist(ctx.user_id, rid)
        result["facts"] = symbols[:5]
        result["discovered"] = symbols[:5]
    elif name == "get_bars":
        bars = await ingest.bars(symbol, args["limit"], rid)
        if not bars:
            result["missing"] = [f"{symbol} 行情数据不可用"]
        else:
            # Dataset identities include the input and exact returned bar version.
            digest = hashlib.sha256(repr((symbol, bars)).encode()).hexdigest()[:16]
            dataset_id = f"bars-{digest}"
            ctx.datasets[dataset_id] = bars
            ctx.cache.bars[symbol] = bars
            last = bars[-1]
            result.update(
                datasetId=dataset_id,
                symbol=symbol,
                latestBar=str(last.trade_date),
                count=len(bars),
                adjust="qfq" if last.adjusted else "none",
            )
            result["evidence"] = [
                evidence_dict(
                    rules.Evidence(
                        "",
                        "price",
                        f"{symbol} 日线截至 {last.trade_date}，收盘 {last.close:.2f} 元，"
                        f"成交量 {last.volume:.0f} 股，"
                        f"{'前复权' if last.adjusted else '不复权'}口径",
                        "日线行情",
                        last.trade_date,
                        {"close": round(last.close, 2), "volume": round(last.volume, 0)},
                    ),
                    symbol,
                ),
                evidence_dict(observations.technical(symbol, bars, ""), symbol),
            ]
    elif name == "get_stock_news":
        today = ctx.today or rules.today_shanghai()
        news = await ingest.stock_news(symbol, 10, rid)
        for item in news:
            try:
                published = date.fromisoformat(item.published_at[:10])
            except ValueError:
                continue
            if rules.within_window(published, today):
                result["evidence"].append(
                    evidence_dict(
                        rules.Evidence(
                            "",
                            "news",
                            f"{item.title[:300]}。{item.summary[:1000]}",
                            item.source,
                            published,
                            url=item.url,
                        ),
                        symbol,
                    )
                )
        if not result["evidence"]:
            result["missing"] = [f"{symbol} 近十天没有可用新闻证据"]
    elif name == "get_hot_stocks":
        for item in await ingest.hot(10, rid):
            result["evidence"].append(
                evidence_dict(
                    rules.Evidence(
                        "",
                        "hot",
                        f"人气榜第 {item.rank} 名：{item.symbol} {item.name}，"
                        f"涨跌幅 {item.change_pct:.2f}%",
                        "ingest:hot",
                        numbers={"change_pct": round(item.change_pct, 2)},
                    ),
                    item.symbol,
                )
            )
    elif name in {"get_market_indices", "get_sector_overview"}:
        data = await ingest.overview("indices" if name == "get_market_indices" else "sectors", rid)
        for row in data.get("items", [])[:10]:
            numbers = {
                str(k): float(v)
                for k, v in row.items()
                if isinstance(v, (int, float)) and not isinstance(v, bool)
            }
            result["evidence"].append(
                evidence_dict(
                    rules.Evidence(
                        "",
                        "concept",
                        json.dumps(row, ensure_ascii=False),
                        str(row.get("source", name)),
                        numbers=numbers,
                    )
                )
            )
    elif name == "analyze_technical":
        from agent.graph.technical import analyze

        request = TechnicalArgs.model_validate(args)
        bars = ctx.datasets.get(request.datasetId)
        if not bars or ctx.cache.bars.get(symbol) is not bars:
            raise ValueError("数据集与标的不匹配，请重新获取日线")
        if ctx.technical_calls >= 3 or ctx.charts_per_symbol.get(symbol, 0) >= 2:
            raise ValueError("技术工具预算已耗尽")
        ctx.technical_calls += 1
        ctx.charts_per_symbol[symbol] = ctx.charts_per_symbol.get(symbol, 0) + 1
        result.update(await analyze(ctx, request, call_id))
    else:
        kind = {
            "get_quote": "quote",
            "get_intraday": "intraday",
            "get_fund_flow": "flows",
            "get_financials": "financials",
        }[name]
        data = await ingest.snapshot(symbol, kind, rid)
        if kind == "flows":
            result["missing"].extend(str(error) for error in data.get("errors", []))
        item = observations.snapshot(symbol, kind, data, "")
        if item:
            result["evidence"] = [evidence_dict(item, symbol)]
        else:
            if not result["missing"]:
                result["missing"] = [f"{symbol} {TOOLS[name].title}暂不可用"]
    return result


async def execute_tool(
    call: dict[str, Any], ctx: RunContext, parent_id: str, permitted: bool = True
) -> dict[str, Any]:
    name, call_id = str(call.get("name", "")), str(call["id"])
    spec = TOOLS.get(name)
    title = spec.title if spec else "未知工具"
    trace(
        call_id,
        title,
        "running",
        f"正在{title}",
        parentId=parent_id,
        kind="tool",
        tool=name,
        node="tools",
        arguments=public(call.get("args", {}), ctx),
    )
    try:
        if not permitted or ctx.remaining() <= 30:
            raise ValueError("研究预算已耗尽，请根据已有证据回答")
        if spec is None:
            raise ValueError("工具未注册")
        args = spec.args.model_validate(call.get("args", {})).model_dump()
        symbol = args.get("symbol")
        if symbol and symbol not in ctx.allowed_symbols:
            scope = "、".join(sorted(ctx.allowed_symbols)) or "尚未确认"
            raise ValueError(
                f"标的{symbol}不在本次研究范围内；当前范围：{scope}。请按当前范围查询或询问用户"
            )
        fingerprint = name + json.dumps(args, sort_keys=True, ensure_ascii=False)
        cached = ctx.tool_cache.get(fingerprint)
        if cached is not None:
            result = {**cached, "cached": True}
        else:
            timeout = 14 if name == "analyze_technical" else MARKET_QUERY_SECONDS
            result = await asyncio.wait_for(
                dispatch(name, args, ctx, call_id), min(timeout, ctx.remaining() - 30)
            )
            if not result["evidence"] and not result["facts"] and not result["missing"]:
                result["missing"] = [f"{title}未返回可用数据"]
            result = public(result, ctx)
            result["status"] = "partial" if result["missing"] else "ok"
            # Identical requests reuse results within this run, including empty/error results.
            ctx.tool_cache[fingerprint] = result
        return {**result, "callId": call_id, "tool": name, "observedAt": int(time.time() * 1000)}
    except (ValueError, ValidationError) as exc:
        message = str(exc) if not isinstance(exc, ValidationError) else "工具参数格式错误"
        error = public(message, ctx)
        status = "rejected"
    except UpstreamError as exc:
        error = "个股资金流数据源暂时限流，请稍后重试" if (
            name == "get_fund_flow" and exc.code == 50301
        ) else f"{title}数据源暂不可用，请稍后重试"
        status = "unavailable"
    except Exception as exc:
        error = f"{title}未完成（{type(exc).__name__}），请使用其他证据或说明缺失"
        status = "unavailable"
    result = {
        "status": status,
        "callId": call_id,
        "tool": name,
        "evidence": [],
        "facts": [],
        "missing": [error],
        "error": error,
    }
    # Do not copy provider exception strings, which can contain credentials.
    if spec is not None and status == "unavailable":
        ctx.tool_cache[name + json.dumps(args, sort_keys=True, ensure_ascii=False)] = result
    return result


def safe_call_id(request_id: str, turn: int, index: int) -> str:
    return re.sub(r"[^A-Za-z0-9-]", "-", f"call-{request_id}-{turn}-{index}")
