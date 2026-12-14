from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Bar:
    """One daily bar in yuan and shares, ordered by trade_date."""

    trade_date: date
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: float | None = None
    adjusted: bool = False
