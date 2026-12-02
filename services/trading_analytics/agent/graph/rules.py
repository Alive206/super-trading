"""Deterministic rules for the analysis graph: evidence, confidence and the critic.

Nothing here calls a model or the network. The graph uses these functions so that the parts that
decide correctness can be tested directly.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal

Confidence = Literal["high", "medium", "low"]
Direction = Literal["up", "down", "neutral"]

# A latest bar older than this many calendar days means the price data is stale.
STALE_BAR_DAYS = 7
# News older than this many days is outside the analysis window.
NEWS_WINDOW_DAYS = 10
MIN_NEWS_EVIDENCE = 2
MIN_PRICE_EVIDENCE = 1


@dataclass(frozen=True)
class Evidence:
    """One citable fact. id is what the analyst cites, like [E3]."""

    id: str
    kind: Literal["price", "news", "hot", "concept", "technical"]
    text: str
    source: str
    published: date | None = None
    # Numeric facts the critic checks against the answer text, keyed by a label.
    numbers: dict[str, float] = field(default_factory=dict)
    url: str | None = None


@dataclass(frozen=True)
class DataAvailability:
    """Which data sources produced results. A missing source lowers confidence."""

    price_ok: bool
    news_ok: bool
    hot_ok: bool
    latest_bar: date | None


def evidence_id(index: int) -> str:
    return f"E{index}"


def assess_confidence(
    evidence: Iterable[Evidence],
    availability: DataAvailability,
    today: date,
) -> Confidence:
    """Confidence comes from data coverage only. The model cannot set it.

    low    - price data missing, stale, or too little evidence.
    medium - price present, but news evidence is thin or a source failed.
    high   - price fresh and news evidence meets the minimum.
    """
    items = list(evidence)
    news_count = sum(1 for e in items if e.kind == "news")
    price_count = sum(1 for e in items if e.kind == "price")

    if not availability.price_ok or price_count < MIN_PRICE_EVIDENCE:
        return "low"
    if availability.latest_bar is None or (today - availability.latest_bar).days > STALE_BAR_DAYS:
        return "low"
    if not availability.news_ok or news_count < MIN_NEWS_EVIDENCE:
        return "medium"
    return "high"


def within_window(published: date | None, today: date) -> bool:
    if published is None:
        return False
    return timedelta(0) <= (today - published) <= timedelta(days=NEWS_WINDOW_DAYS)


_CITE_RE = re.compile(r"\[(E\d+)\]")
_NUM_RE = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")


@dataclass(frozen=True)
class CriticVerdict:
    ok: bool
    problems: list[str]


def critique(
    answer: str,
    evidence: Iterable[Evidence],
    today: date,
    *,
    numeric_tolerance: float = 0.01,
) -> CriticVerdict:
    """Rule checks run before any model review. A failing verdict goes back to the analyst.

    1. Every [E#] citation must name a real evidence item.
    2. Every news item cited must be inside the time window.
    3. Numbers the answer states as price facts must match a value in the evidence.
    """
    known = {e.id: e for e in evidence}
    problems: list[str] = []

    cited = set(_CITE_RE.findall(answer))
    for cid in sorted(cited):
        if cid not in known:
            problems.append(f"引用了不存在的证据 [{cid}]")
            continue
        item = known[cid]
        if item.kind == "news" and not within_window(item.published, today):
            problems.append(f"引用的新闻 [{cid}] 不在时间窗口内")

    allowed: set[float] = set()
    for item in known.values():
        allowed.update(item.numbers.values())
    # Citation tags like [E3] are identifiers, not figures. Remove them before reading numbers.
    prose = _CITE_RE.sub(" ", answer)
    prose = re.sub(r"\bchart-[A-Za-z0-9-]+\b", " ", prose)
    # Stock codes, calendar dates and indicator periods are identifiers, not price claims.
    prose = re.sub(r"\b\d{6}\.(?:SH|SZ|BJ)\b|\b\d{4}-\d{2}-\d{2}\b", " ", prose)
    prose = re.sub(r"\b(?:MA|RSI|EMA)\d+\b", " ", prose, flags=re.IGNORECASE)
    # Compare compact Chinese units to the original shares/yuan numeric facts.
    prose = re.sub(
        r"(-?\d+(?:\.\d+)?)\s*(万|亿)(?:股|元|手)?",
        lambda m: str(float(m[1]) * (10000 if m[2] == "万" else 100000000)),
        prose,
    )
    for match in _NUM_RE.findall(prose):
        value = float(match)
        if value in _ORDINALS or _is_date_like(match):
            continue
        if any(abs(value - a) <= numeric_tolerance * max(1.0, abs(a)) for a in allowed):
            continue
        problems.append(f"数字 {match} 在证据中找不到对应来源")

    return CriticVerdict(ok=not problems, problems=problems)


# Small counts and ordinals ("1 个月", "2 条新闻") are not price facts. Anything else must match.
_ORDINALS = frozenset({0.0, 1.0, 2.0, 3.0, 4.0, 5.0})


def _is_date_like(token: str) -> bool:
    return len(token) == 4 and token.startswith(("19", "20"))


MAX_ANALYST_ROUNDS = 2


def within_round_budget(round_no: int) -> bool:
    """round_no counts completed analyst rounds. Stop after MAX_ANALYST_ROUNDS."""
    return round_no < MAX_ANALYST_ROUNDS


def today_shanghai() -> date:
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("Asia/Shanghai")).date()
