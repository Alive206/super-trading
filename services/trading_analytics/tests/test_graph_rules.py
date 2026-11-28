"""Tests for the deterministic rules: confidence, citation checking and the round budget."""

from __future__ import annotations

from datetime import date, timedelta

from agent.graph.rules import (
    MAX_ANALYST_ROUNDS,
    DataAvailability,
    Evidence,
    assess_confidence,
    critique,
    within_round_budget,
    within_window,
)

TODAY = date(2026, 11, 28)


def ev_price(idx: int, close: float) -> Evidence:
    return Evidence(id=f"E{idx}", kind="price", text=f"close {close}", source="ingest",
                    numbers={"close": close})


def ev_news(idx: int, published: date, title: str = "news") -> Evidence:
    return Evidence(id=f"E{idx}", kind="news", text=title, source="eastmoney", published=published)


# ---- assess_confidence ----

def test_confidence_low_when_price_missing() -> None:
    avail = DataAvailability(price_ok=False, news_ok=True, hot_ok=True, latest_bar=TODAY)
    assert assess_confidence([ev_news(1, TODAY)], avail, TODAY) == "low"


def test_confidence_low_when_latest_bar_is_stale() -> None:
    avail = DataAvailability(price_ok=True, news_ok=True, hot_ok=True,
                              latest_bar=TODAY - timedelta(days=8))
    evidence = [ev_price(1, 10.0), ev_news(2, TODAY), ev_news(3, TODAY)]
    assert assess_confidence(evidence, avail, TODAY) == "low"


def test_confidence_medium_when_news_is_thin() -> None:
    avail = DataAvailability(price_ok=True, news_ok=True, hot_ok=True, latest_bar=TODAY)
    evidence = [ev_price(1, 10.0), ev_news(2, TODAY)]  # only 1 news item, need 2
    assert assess_confidence(evidence, avail, TODAY) == "medium"


def test_confidence_medium_when_news_source_failed() -> None:
    avail = DataAvailability(price_ok=True, news_ok=False, hot_ok=True, latest_bar=TODAY)
    evidence = [ev_price(1, 10.0), ev_news(2, TODAY), ev_news(3, TODAY)]
    assert assess_confidence(evidence, avail, TODAY) == "medium"


def test_confidence_high_when_fresh_price_and_enough_news() -> None:
    avail = DataAvailability(price_ok=True, news_ok=True, hot_ok=True, latest_bar=TODAY)
    evidence = [ev_price(1, 10.0), ev_news(2, TODAY), ev_news(3, TODAY - timedelta(days=1))]
    assert assess_confidence(evidence, avail, TODAY) == "high"


# ---- within_window ----

def test_within_window_accepts_today_and_boundary() -> None:
    assert within_window(TODAY, TODAY) is True
    assert within_window(TODAY - timedelta(days=10), TODAY) is True


def test_within_window_rejects_too_old_and_future() -> None:
    assert within_window(TODAY - timedelta(days=11), TODAY) is False
    assert within_window(TODAY + timedelta(days=1), TODAY) is False


def test_within_window_rejects_missing_date() -> None:
    assert within_window(None, TODAY) is False


# ---- critique: citations ----

def test_critique_passes_on_valid_citations_and_numbers() -> None:
    evidence = [ev_price(1, 1480.5), ev_news(2, TODAY)]
    answer = "收盘价为 1480.5 元 [E1]，依据近期新闻 [E2]。"
    verdict = critique(answer, evidence, TODAY)
    assert verdict.ok, verdict.problems


def test_critique_rejects_citation_to_unknown_evidence() -> None:
    evidence = [ev_price(1, 1480.5)]
    verdict = critique("参考 [E9] 做出判断。", evidence, TODAY)
    assert not verdict.ok
    assert any("E9" in p for p in verdict.problems)


def test_critique_rejects_news_citation_outside_window() -> None:
    stale_news = ev_news(1, TODAY - timedelta(days=30))
    verdict = critique("依据新闻 [E1] 判断。", [stale_news], TODAY)
    assert not verdict.ok
    assert any("时间窗口" in p for p in verdict.problems)


def test_critique_rejects_number_with_no_matching_evidence() -> None:
    evidence = [ev_price(1, 1480.5)]
    verdict = critique("目标价 1500.0 元 [E1]。", evidence, TODAY)
    assert not verdict.ok
    assert any("1500.0" in p for p in verdict.problems)


def test_critique_accepts_number_within_tolerance() -> None:
    evidence = [ev_price(1, 1480.50)]
    verdict = critique("收盘 1480.51 [E1]。", evidence, TODAY, numeric_tolerance=0.01)
    assert verdict.ok, verdict.problems


def test_critique_ignores_citation_tag_digits_as_numbers() -> None:
    # The citation [E3] must not be read as the figure "3".
    evidence = [ev_price(1, 1480.5), ev_news(2, TODAY), ev_news(3, TODAY)]
    verdict = critique("参考 [E3] 的报道。", evidence, TODAY)
    assert verdict.ok, verdict.problems


def test_critique_allows_small_ordinal_counts() -> None:
    evidence = [ev_price(1, 1480.5)]
    verdict = critique("近 2 条新闻支持该结论 [E1]。", evidence, TODAY)
    assert verdict.ok, verdict.problems


def test_critique_allows_four_digit_years() -> None:
    evidence = [ev_news(1, TODAY)]
    verdict = critique("2026 年中期分红方案已披露 [E1]。", evidence, TODAY)
    assert verdict.ok, verdict.problems


# ---- round budget ----

def test_round_budget_allows_up_to_max_rounds() -> None:
    assert within_round_budget(0) is True
    assert within_round_budget(MAX_ANALYST_ROUNDS - 1) is True


def test_round_budget_stops_at_max_rounds() -> None:
    assert within_round_budget(MAX_ANALYST_ROUNDS) is False
    assert within_round_budget(MAX_ANALYST_ROUNDS + 1) is False
