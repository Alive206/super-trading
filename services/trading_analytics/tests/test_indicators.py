"""Indicator tests. Expected values are computed by hand, not by calling the implementation."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from agent.tools.indicators import (
    Bar,
    amplitude,
    moving_average,
    rsi,
    volume_ratio,
)


def _bars(closes: list[float], volumes: list[float] | None = None) -> list[Bar]:
    start = date(2026, 11, 1)
    vols = volumes or [1000.0] * len(closes)
    return [
        Bar(
            trade_date=start + timedelta(days=i),
            open=c,
            high=c + 1,
            low=c - 1,
            close=c,
            volume=vols[i],
        )
        for i, c in enumerate(closes)
    ]


def test_moving_average_matches_hand_calculation() -> None:
    # (6 + 7 + 8 + 9 + 10) / 5 = 8
    assert moving_average(_bars([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]), 5) == pytest.approx(8.0)


def test_moving_average_insufficient_data_is_none_not_zero() -> None:
    assert moving_average(_bars([1, 2, 3]), 5) is None


def test_rsi_all_gains_is_100() -> None:
    closes = [float(i) for i in range(1, 20)]  # strictly rising
    assert rsi(_bars(closes), 14) == pytest.approx(100.0)


def test_rsi_all_losses_is_0() -> None:
    closes = [float(100 - i) for i in range(20)]  # strictly falling
    assert rsi(_bars(closes), 14) == pytest.approx(0.0)


def test_rsi_flat_series_is_neutral_50() -> None:
    assert rsi(_bars([10.0] * 20), 14) == pytest.approx(50.0)


def test_rsi_needs_period_plus_one_bars() -> None:
    assert rsi(_bars([float(i) for i in range(14)]), 14) is None  # 14 bars, need 15


def test_rsi_net_upward_drift_reads_above_50() -> None:
    # 没有手算的精确值，只断言方向：交替 +1 与 -0.5 的序列净上涨，RSI 应在 50 与 100 之间。
    closes = [10.0]
    for i in range(20):
        closes.append(closes[-1] + (1.0 if i % 2 == 0 else -0.5))
    value = rsi(_bars(closes), 14)
    assert value is not None
    assert 50.0 < value < 100.0


def test_volume_ratio_hand_example() -> None:
    # 前 5 日成交量均为 1000，最新日为 2500 -> 2500 / 1000 = 2.5
    bars = _bars([10.0] * 6, volumes=[1000.0] * 5 + [2500.0])
    assert volume_ratio(bars, 5) == pytest.approx(2.5)


def test_volume_ratio_zero_average_is_none() -> None:
    bars = _bars([10.0] * 6, volumes=[0.0] * 5 + [100.0])
    assert volume_ratio(bars, 5) is None


def test_amplitude_hand_example() -> None:
    # 前收 10，最高 11，最低 9 -> (11 - 9) / 10 = 0.2
    bars = [
        Bar(date(2026, 11, 1), 10, 10, 10, 10.0, 1),
        Bar(date(2026, 11, 2), 10, 11, 9, 10.5, 1),
    ]
    assert amplitude(bars) == pytest.approx(0.2)


def test_amplitude_needs_two_bars() -> None:
    assert amplitude(_bars([10.0])) is None
