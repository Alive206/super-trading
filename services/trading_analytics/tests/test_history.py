"""Validate Tencent pages without live requests, including early dates and raw units."""

from datetime import date
from unittest.mock import Mock, patch

import pytest

from ingest.datasource import history
from ingest.datasource.errors import SourceError


def test_raw_history_page_filters_provider_padding_and_converts_units() -> None:
    payload = (
        'kline_page={"code":0,"data":{"sz000530":{"day":['
        '["1993-12-08","10","10.5","11","9","12",{},"1","1.26"],'
        '["1993-12-09","10","10.5","11","9","12",{},"1","1.26"]]}}}'
    )
    with patch("ingest.datasource.history._get", return_value=Mock(text=payload)):
        rows = history.page("000530.SZ", "day", date(1993, 12, 8), date(1993, 12, 8))
    assert len(rows) == 1
    assert rows[0].volume == 1200 and rows[0].amount == 12600
    assert rows[0].close == 10.5 and rows[0].high == 11


def test_history_start_is_not_clamped_to_2015() -> None:
    with patch(
        "ingest.datasource.history._get",
        return_value=Mock(text='trend={"code":0,"data":[["1993-12-08","1"],["1993-12-10","1"]]}'),
    ):
        assert history.first_date("000530.SZ") == date(1993, 12, 8)


def test_missing_source_series_is_failure_not_empty_cache_coverage() -> None:
    with (
        patch(
            "ingest.datasource.history._get",
            return_value=Mock(text='{"code":0,"data":{"sz000530":{}}}'),
        ),
        pytest.raises(SourceError),
    ):
        history.page("000530.SZ", "day", date(1993, 12, 8), date(1993, 12, 9))
