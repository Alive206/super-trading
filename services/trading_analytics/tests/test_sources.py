"""Source adapter tests. Live AkShare calls need network access; Tushare needs a token."""

from __future__ import annotations

import os
from datetime import date

import pytest

from ingest.datasource import akshare_src
from ingest.datasource.errors import SourceDisabledError, SourceError, SourceRateLimitedError
from ingest.datasource.fetch import call_with_retry
from ingest.datasource.tushare_src import TushareSource

LIVE = os.environ.get("ST_LIVE_TESTS") == "1"


@pytest.mark.skipif(not LIVE, reason="set ST_LIVE_TESTS=1 to call AkShare over the network")
def test_akshare_live_bars_and_factors_for_moutai() -> None:
    start = date(2024, 1, 1)
    end = date(2024, 2, 29)
    bars = akshare_src.em_bars("600519", "day", start, end)
    assert bars, "EastMoney returned no bars"
    first = bars[0]
    assert first.open > 0 and first.close > 0
    assert first.volume > 0 and first.amount > 0
    factors = akshare_src.sina_factors("600519.SH")
    assert factors, "Sina returned no qfq factors"
    assert all(f.factor > 0 for f in factors)
    assert all(f.trade_date != akshare_src.SINA_SENTINEL for f in factors)
    assert [f.trade_date for f in factors] == sorted(f.trade_date for f in factors)


def test_tushare_disabled_without_token() -> None:
    source = TushareSource("")
    assert not source.enabled
    with pytest.raises(SourceDisabledError):
        source.bars("600519.SH", "day", date(2024, 1, 1), date(2024, 1, 31))


def test_tushare_rate_limit_is_distinguished_from_provider_failure() -> None:
    class RateLimitedClient:
        def daily(self, **params: str) -> None:
            raise RuntimeError("接口频率超限")

    source = TushareSource("test-token")
    source._pro = RateLimitedClient()
    with pytest.raises(SourceRateLimitedError):
        source.bars("600519.SH", "day", date(2024, 1, 1), date(2024, 1, 31))


async def test_call_with_retry_retries_then_raises_source_error() -> None:
    calls = 0

    def flaky() -> int:
        nonlocal calls
        calls += 1
        raise SourceError("boom")

    with pytest.raises(SourceError):
        await call_with_retry(flaky, timeout=5.0, retries=2, label="flaky")
    assert calls == 3


async def test_call_with_retry_does_not_retry_disabled_source() -> None:
    calls = 0

    def disabled() -> int:
        nonlocal calls
        calls += 1
        raise SourceDisabledError("off")

    with pytest.raises(SourceDisabledError):
        await call_with_retry(disabled, timeout=1.0, retries=2)
    assert calls == 1


async def test_call_with_retry_does_not_retry_rate_limited_source() -> None:
    calls = 0

    def limited() -> int:
        nonlocal calls
        calls += 1
        raise SourceRateLimitedError("limited")

    with pytest.raises(SourceRateLimitedError):
        await call_with_retry(limited, timeout=1.0, retries=2)
    assert calls == 1


async def test_call_with_retry_returns_empty_result_as_is() -> None:
    def empty() -> list[int]:
        return []

    assert await call_with_retry(empty, timeout=1.0) == []
