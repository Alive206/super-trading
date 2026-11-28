"""Analysis graph: classify -> fetch -> analyst -> critic -> (analyst | compose).

State is serializable and holds no secrets. The chat model is not in state. It reaches nodes through
config["configurable"]["llm"], which LangGraph's Postgres checkpointer does not persist (verified in
langgraph/checkpoint/postgres/aio.py: aput keeps only thread_id, checkpoint_ns and checkpoint_id).
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from agent.clients.ingest import IngestClient
from agent.graph import rules
from agent.graph.rules import Evidence

Route = Literal["stock", "market", "other"]

SYSTEM_PROMPT = """你是一名证券研究助理，只根据给出的证据作答。
规则：
1. 每个事实性陈述后用 [E编号] 标注证据来源，只能引用已给出的编号。
2. 不得编造证据中没有的数字、日期或新闻。证据不足时明确写出“证据不足”。
3. 给出短期（1 至 5 个交易日）方向判断：up（看涨）、down（看跌）或 neutral（中性），并说明依据。
4. 给出至少两种情景，各写触发条件与失效条件。
5. 本系统不下单，不提供买卖指令。结尾写：仅供研究参考，不构成投资建议。
"""


class AgentState(TypedDict, total=False):
    question: str
    symbols: list[str]
    route: Route
    evidence: list[dict[str, Any]]  # Evidence as plain dicts so the state serializes
    data_ok: dict[str, bool]
    latest_bar: str | None
    draft: str
    problems: list[str]
    rounds: int
    final: str
    confidence: str
    notes: list[str]


def _llm(config: RunnableConfig) -> BaseChatModel:
    model = config.get("configurable", {}).get("llm")
    if model is None:
        raise RuntimeError("llm is not provided in configurable")
    return model  # type: ignore[no-any-return]


def _ingest(config: RunnableConfig) -> IngestClient:
    client = config.get("configurable", {}).get("ingest")
    if client is None:
        raise RuntimeError("ingest client is not provided in configurable")
    return client  # type: ignore[no-any-return]


def _request_id(config: RunnableConfig) -> str:
    return str(config.get("configurable", {}).get("request_id", ""))


def _today(config: RunnableConfig) -> Any:
    fixed = config.get("configurable", {}).get("today")
    return fixed if fixed is not None else rules.today_shanghai()


async def classify(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Route by symbols. No symbol and no market keyword means "other"."""
    symbols = state.get("symbols", [])
    if symbols:
        return {"route": "stock", "notes": []}
    keywords = ("热点", "市场", "大盘", "板块", "新闻")
    if any(k in state.get("question", "") for k in keywords):
        return {"route": "market", "notes": []}
    return {"route": "other", "notes": ["问题需要指定标的，或是市场热点相关问题"]}


async def fetch(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Collect price, news and hot-rank evidence in parallel.

    A failed source is recorded in notes, never replaced with invented data.
    """
    ingest = _ingest(config)
    request_id = _request_id(config)
    symbols = state.get("symbols", [])
    notes: list[str] = []
    evidence: list[Evidence] = []
    data_ok = {"price": False, "news": False, "hot": False}
    latest_bar: str | None = None

    async def price_for(symbol: str) -> list[Any]:
        return await ingest.bars(symbol, 60, request_id)

    async def news_for(symbol: str) -> list[Any]:
        return await ingest.stock_news(symbol, 10, request_id)

    tasks: dict[str, Any] = {}
    if symbols:
        for s in symbols:
            tasks[f"price:{s}"] = price_for(s)
            tasks[f"news:{s}"] = news_for(s)
    tasks["hot"] = ingest.hot(10, request_id)

    keys = list(tasks)
    results = await asyncio.gather(*tasks.values(), return_exceptions=True)
    by_key = dict(zip(keys, results, strict=True))

    today = _today(config)
    idx = 0

    def next_id() -> str:
        nonlocal idx
        idx += 1
        return rules.evidence_id(idx)

    for s in symbols:
        bars_result = by_key[f"price:{s}"]
        if isinstance(bars_result, BaseException) or not bars_result:
            notes.append(f"{s} 行情数据不可用")
        else:
            data_ok["price"] = True
            last = bars_result[-1]
            latest_bar = last.trade_date.isoformat()
            evidence.append(Evidence(
                id=next_id(), kind="price",
                text=f"{s} 最新收盘 {last.close:.2f}，成交量 {last.volume:.0f}",
                source="ingest:bars", published=last.trade_date,
                numbers={"close": round(last.close, 2), "volume": round(last.volume, 0)},
            ))

        news_result = by_key[f"news:{s}"]
        if isinstance(news_result, BaseException):
            notes.append(f"{s} 新闻数据不可用")
        else:
            data_ok["news"] = True
            for n in news_result:
                published = _as_date(n.published_at)
                if not rules.within_window(published, today):
                    continue
                evidence.append(Evidence(
                    id=next_id(), kind="news",
                    text=f"{n.title}。{n.summary}",
                    source=f"{n.source} {n.published_at}",
                    published=published,
                ))

    hot_result = by_key["hot"]
    if isinstance(hot_result, BaseException):
        notes.append("人气榜数据不可用")
    else:
        data_ok["hot"] = True
        for h in hot_result[:10]:
            evidence.append(Evidence(
                id=next_id(), kind="hot",
                text=f"人气榜第 {h.rank} 名：{h.symbol} {h.name}，涨跌幅 {h.change_pct:.2f}%",
                source="ingest:hot",
                numbers={"change_pct": round(h.change_pct, 2)},
            ))

    return {
        "evidence": [_evidence_dict(e) for e in evidence],
        "data_ok": data_ok,
        "latest_bar": latest_bar,
        "notes": notes,
    }


def _as_date(text: str) -> Any:
    from datetime import date as _date
    try:
        return _date.fromisoformat(text[:10])
    except ValueError:
        return None


def _evidence_dict(e: Evidence) -> dict[str, Any]:
    return {
        "id": e.id,
        "kind": e.kind,
        "text": e.text,
        "source": e.source,
        "published": e.published.isoformat() if e.published else None,
        "numbers": dict(e.numbers),
    }


def _evidence_from_state(state: AgentState) -> list[Evidence]:
    from datetime import date as _date

    out: list[Evidence] = []
    for d in state.get("evidence", []):
        published = _date.fromisoformat(d["published"]) if d.get("published") else None
        out.append(Evidence(
            id=d["id"], kind=d["kind"], text=d["text"], source=d["source"],
            published=published, numbers=dict(d.get("numbers", {})),
        ))
    return out


def _evidence_block(evidence: list[Evidence]) -> str:
    return "\n".join(f"[{e.id}] ({e.kind}, {e.source}) {e.text}" for e in evidence)


async def analyst(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Draft an answer from the evidence. Prior problems from the critic are shown to the model."""
    llm = _llm(config)
    evidence = _evidence_from_state(state)
    symbols_text = ", ".join(state.get("symbols", [])) or "无"
    prompt = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=(
            f"问题：{state.get('question', '')}\n"
            f"标的：{symbols_text}\n\n"
            f"证据：\n{_evidence_block(evidence)}"
        )),
    ]
    problems = state.get("problems", [])
    if problems:
        bullets = "\n- ".join(problems)
        prompt.append(HumanMessage(content=f"上一版存在以下问题，请修正后重写：\n- {bullets}"))

    # Chunks are forwarded as they arrive so the browser can show the draft while it is written.
    # The critic still checks the complete text. The chunk stream is provisional, and the final
    # answer comes from the compose step only.
    writer = get_stream_writer()
    parts: list[str] = []
    async for chunk in llm.astream(prompt):
        piece = chunk.content if isinstance(chunk.content, str) else ""
        if not piece:
            continue
        parts.append(piece)
        writer({"type": "token", "text": piece})
    text = "".join(parts)
    return {"draft": text, "rounds": state.get("rounds", 0) + 1}


async def critic(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Rule checks only. A broken draft never costs a model call."""
    verdict = rules.critique(state.get("draft", ""), _evidence_from_state(state), _today(config))
    return {"problems": verdict.problems}


def route_after_critic(state: AgentState) -> Literal["analyst", "compose"]:
    if state.get("problems") and rules.within_round_budget(state.get("rounds", 0)):
        return "analyst"
    return "compose"


async def compose(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Finalize the answer. Confidence comes from data coverage, never from the model."""
    evidence = _evidence_from_state(state)
    data_ok = state.get("data_ok", {})
    availability = rules.DataAvailability(
        price_ok=bool(data_ok.get("price")),
        news_ok=bool(data_ok.get("news")),
        hot_ok=bool(data_ok.get("hot")),
        latest_bar=_parse_day(state.get("latest_bar")),
    )
    confidence = rules.assess_confidence(evidence, availability, _today(config))

    body = state.get("draft", "")
    if state.get("problems"):
        body = (
            "注意：以下结论未通过证据校验，仅供参考。\n"
            + "\n".join(f"- {p}" for p in state["problems"])
            + "\n\n"
            + body
        )
    return {"final": body, "confidence": confidence}


def _parse_day(value: str | None) -> Any:
    from datetime import date as _date
    return _date.fromisoformat(value) if value else None


async def other(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    return {
        "final": "请在问题中指定一个标的（如 600519.SH），或询问市场热点。",
        "confidence": "low",
    }


def route_after_classify(state: AgentState) -> Literal["fetch", "other"]:
    return "other" if state.get("route") == "other" else "fetch"


def build_graph(checkpointer: Any) -> Any:
    g = StateGraph(AgentState)
    g.add_node("classify", classify)
    g.add_node("fetch", fetch)
    g.add_node("analyst", analyst)
    g.add_node("critic", critic)
    g.add_node("compose", compose)
    g.add_node("other", other)

    g.add_edge(START, "classify")
    g.add_conditional_edges("classify", route_after_classify, {"fetch": "fetch", "other": "other"})
    g.add_edge("fetch", "analyst")
    g.add_edge("analyst", "critic")
    g.add_conditional_edges(
        "critic", route_after_critic, {"analyst": "analyst", "compose": "compose"}
    )
    g.add_edge("compose", END)
    g.add_edge("other", END)
    return g.compile(checkpointer=checkpointer)
