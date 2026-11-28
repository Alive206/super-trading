from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ingest.domain import Adjust, BarView

PRICE_Q = Decimal("0.0001")


def adjust_bars(
    rows: Sequence[BarView], latest: Decimal | None, adjust: Adjust
) -> tuple[list[dict[str, Any]], bool]:
    """qfq = raw * latest_factor / factor_t. Returns raw bars if any factor is missing."""
    ratios = _ratios(rows, latest) if adjust == "qfq" else None
    if ratios is None:
        return [_bar(row, Decimal(1)) for row in rows], False
    return [_bar(row, ratio) for row, ratio in zip(rows, ratios, strict=True)], True


def _ratios(rows: Sequence[BarView], latest: Decimal | None) -> list[Decimal] | None:
    if latest is None:
        return None
    ratios: list[Decimal] = []
    for row in rows:
        if row.factor is None:
            return None
        ratios.append(latest / row.factor)
    return ratios


def _bar(row: BarView, ratio: Decimal) -> dict[str, Any]:
    return {
        "date": row.trade_date.isoformat(),
        "open": _price(row.open * ratio),
        "high": _price(row.high * ratio),
        "low": _price(row.low * ratio),
        "close": _price(row.close * ratio),
        "volume": row.volume,
        "amount": float(row.amount),
    }


def _price(value: Decimal) -> float:
    return float(value.quantize(PRICE_Q, rounding=ROUND_HALF_UP))
