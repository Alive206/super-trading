"""Technical indicators computed from daily bars. Pure functions, no I/O.

Every function returns None when there are not enough bars. Callers (and the critic) treat None as
"insufficient evidence", never as zero.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Bar:
    """One daily bar in yuan and shares. Sorted ascending by trade_date by the caller."""

    trade_date: date
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float | None = None
    adjusted: bool = False


def moving_average(bars: Sequence[Bar], window: int) -> float | None:
    if window <= 0 or len(bars) < window:
        return None
    tail = bars[-window:]
    return sum(b.close for b in tail) / window


def rsi(bars: Sequence[Bar], period: int = 14) -> float | None:
    """Wilder's RSI. Needs period + 1 closes so there is at least one change per period."""
    if period <= 0 or len(bars) < period + 1:
        return None
    closes = [b.close for b in bars]
    changes = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(c, 0.0) for c in changes]
    losses = [max(-c, 0.0) for c in changes]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for g, loss in zip(gains[period:], losses[period:], strict=True):
        avg_gain = (avg_gain * (period - 1) + g) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period

    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - 100.0 / (1.0 + rs)


def volume_ratio(bars: Sequence[Bar], window: int = 5) -> float | None:
    """Latest volume divided by the average volume of the previous `window` sessions."""
    if window <= 0 or len(bars) < window + 1:
        return None
    prior = bars[-(window + 1) : -1]
    avg = sum(b.volume for b in prior) / window
    if avg == 0:
        return None
    return bars[-1].volume / avg


def amplitude(bars: Sequence[Bar]) -> float | None:
    """(high - low) / previous close for the latest bar, as a fraction."""
    if len(bars) < 2:
        return None
    prev_close = bars[-2].close
    if prev_close <= 0:
        return None
    last = bars[-1]
    return (last.high - last.low) / prev_close


def latest_trade_date(bars: Sequence[Bar]) -> date | None:
    return bars[-1].trade_date if bars else None


def macd(bars: Sequence[Bar]) -> tuple[float, float, float] | None:
    """EMA(12)-EMA(26), signal EMA(9), doubled histogram; warm up for 35 bars."""
    if len(bars) < 35:
        return None
    fast = slow = bars[0].close
    signal = 0.0
    difference = 0.0
    for bar in bars[1:]:
        fast += (bar.close - fast) * 2 / 13
        slow += (bar.close - slow) * 2 / 27
        difference = fast - slow
        signal += (difference - signal) * 2 / 10
    return difference, signal, (difference - signal) * 2
