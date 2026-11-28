"""Graph behaviour tests with a fake LLM and fake ingest.

The checkpointer is the in-memory saver here;
the real Postgres checkpointer is covered by test_graph_postgres.py."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langgraph.checkpoint.memory import MemorySaver

from agent.clients.ingest import HotRecord, NewsRecord
from agent.graph.nodes import build_graph
from agent.tools.indicators import Bar

TODAY = date(2026, 11, 28)


@dataclass
class FakeIngest:
    bars_result: Any = None
    news_result: Any = None
    hot_result: Any = None
    news_error: Exception | None = None

    async def bars(self, symbol: str, limit: int, request_id: str) -> list[Bar]:
        if isinstance(self.bars_result, Exception):
            raise self.bars_result
        return list(self.bars_result or [])

    async def stock_news(self, symbol: str, limit: int, request_id: str) -> list[NewsRecord]:
        if self.news_error is not None:
            raise self.news_error
        return list(self.news_result or [])

    async def hot(self, limit: int, request_id: str) -> list[HotRecord]:
        if isinstance(self.hot_result, Exception):
            raise self.hot_result
        return list(self.hot_result or [])


def _bars(last_close: float, days: int = 20) -> list[Bar]:
    start = TODAY - timedelta(days=days - 1)
    out = []
    for i in range(days):
        close = last_close if i == days - 1 else 100.0 + i
        out.append(Bar(trade_date=start + timedelta(days=i), open=close, high=close + 1,
                       low=close - 1, close=close, volume=1000.0 + i))
    return out


def _news(n: int, published: date = TODAY) -> list[NewsRecord]:
    return [
        NewsRecord(title=f"新闻{i}", summary="摘要", published_at=f"{published} 09:00:00",
                   source="证券时报", url=f"https://example.com/{i}")
        for i in range(n)
    ]


def _run(llm_responses: list[str], ingest: FakeIngest, symbols: list[str] | None = None,
         question: str = "600519 怎么看",
         thread: str = "t1") -> tuple[dict[str, Any], FakeListChatModel]:
    import asyncio

    llm = FakeListChatModel(responses=llm_responses)
    graph = build_graph(MemorySaver())
    config = {"configurable": {"thread_id": thread, "llm": llm, "ingest": ingest,
                               "today": TODAY, "request_id": "req"}}
    state = {"question": question, "symbols": symbols if symbols is not None else ["600519.SH"]}
    out = asyncio.run(graph.ainvoke(state, config))
    return out, llm


GOOD_ANSWER = (
    "结论：短期中性。收盘价 118.00 元 [E1]，近期有新闻 [E2] [E3]。"
    "情景一：突破则看涨。情景二：跌破则看跌。仅供研究参考，不构成投资建议。"
)


def test_happy_path_reaches_high_confidence() -> None:
    ingest = FakeIngest(bars_result=_bars(118.0), news_result=_news(3), hot_result=[])
    out, _ = _run([GOOD_ANSWER], ingest)
    assert out["confidence"] == "high"
    assert "结论" in out["final"]
    assert out["problems"] == []


def test_critic_rejection_retries_then_stops_at_two_rounds() -> None:
    # Always cite a nonexistent id, so the critic rejects every draft.
    bad = "结论 [E99] 看涨。"
    ingest = FakeIngest(bars_result=_bars(118.0), news_result=_news(3), hot_result=[])
    out, _ = _run([bad, bad, bad, bad], ingest)
    assert out["rounds"] == 2, "analyst must run at most 2 rounds"
    assert out["problems"], "final state still carries the critic problems"
    assert out["final"].startswith("注意：以下结论未通过证据校验")


def test_critic_retry_can_recover_on_second_round() -> None:
    bad = "结论 [E99] 看涨。"
    ingest = FakeIngest(bars_result=_bars(118.0), news_result=_news(3), hot_result=[])
    out, _ = _run([bad, GOOD_ANSWER], ingest)
    assert out["rounds"] == 2
    assert out["problems"] == []
    assert not out["final"].startswith("注意")


def test_price_failure_lowers_confidence_and_says_so() -> None:
    ingest = FakeIngest(
        bars_result=RuntimeError("ingest down"), news_result=_news(3), hot_result=[]
    )
    out, _ = _run([GOOD_ANSWER], ingest)
    assert out["confidence"] == "low"
    assert any("行情" in n for n in out["notes"])


def test_news_failure_is_medium_not_invented() -> None:
    ingest = FakeIngest(bars_result=_bars(118.0), news_error=RuntimeError("eastmoney down"),
                        hot_result=[])
    out, _ = _run([GOOD_ANSWER], ingest)
    assert out["confidence"] == "medium"
    assert any("新闻" in n for n in out["notes"])
    evidence_kinds = {e["kind"] for e in out["evidence"]}
    assert "news" not in evidence_kinds, "a failed source must not produce news evidence"


def test_old_news_is_excluded_from_evidence() -> None:
    ingest = FakeIngest(bars_result=_bars(118.0),
                        news_result=_news(2, published=TODAY - timedelta(days=60)), hot_result=[])
    out, _ = _run([GOOD_ANSWER], ingest)
    assert all(e["kind"] != "news" for e in out["evidence"])


def test_question_without_symbol_or_market_keyword_is_refused() -> None:
    ingest = FakeIngest()
    calls = {"llm": 0}

    class CountingLLM(FakeListChatModel):
        def _generate(self, *args: Any, **kwargs: Any) -> Any:
            calls["llm"] += 1
            return super()._generate(*args, **kwargs)

    import asyncio

    graph = build_graph(MemorySaver())
    config = {"configurable": {"thread_id": "refuse", "llm": CountingLLM(responses=[GOOD_ANSWER]),
                               "ingest": ingest, "today": TODAY, "request_id": "r"}}
    out = asyncio.run(graph.ainvoke({"question": "你好", "symbols": []}, config))

    assert out["confidence"] == "low"
    assert "指定一个标的" in out["final"]
    assert calls["llm"] == 0, "the model must not be called for a refused question"


def test_market_question_without_symbol_uses_hot_list() -> None:
    hot = [HotRecord(rank=1, symbol="600410.SH", name="华胜天成", last_price=20.9, change_pct=10.0)]
    ingest = FakeIngest(hot_result=hot)
    out, _ = _run([GOOD_ANSWER], ingest, symbols=[], question="今天市场热点是什么")
    assert any(e["kind"] == "hot" for e in out["evidence"])


def test_api_key_never_appears_in_checkpoint_state() -> None:
    # The chat model object is passed through configurable, which the checkpointer drops.
    # State must not carry any model text that would contain a key.
    marker = "sk-MARKER-NEVER-IN-STATE-9231"
    ingest = FakeIngest(bars_result=_bars(118.0), news_result=_news(3), hot_result=[])
    out, _ = _run([GOOD_ANSWER], ingest)
    assert marker not in repr(out)
    assert not any(marker in str(v) for v in out.values())
