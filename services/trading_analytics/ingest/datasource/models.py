from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class RawBar:
    """Prices in yuan, volume in shares, amount in yuan. Adapters convert native units to these."""

    trade_date: date
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float


@dataclass(frozen=True)
class RawFactor:
    trade_date: date
    factor: float


@dataclass(frozen=True)
class RawStock:
    symbol: str
    name: str
    list_status: str
    list_date: date | None
    delist_date: date | None
