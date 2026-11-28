from datetime import date, datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")
BACKFILL_START = date(2015, 1, 1)


def today_shanghai() -> date:
    return datetime.now(TZ).date()
