from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from ingest.scheduler.jobs import Jobs
from ingest.timeutil import TZ

log = logging.getLogger(__name__)

RUN_HOUR = 17
RUN_MINUTE = 30


def next_run_at(now: datetime) -> datetime:
    local = now.astimezone(TZ)
    target = local.replace(hour=RUN_HOUR, minute=RUN_MINUTE, second=0, microsecond=0)
    if target <= local:
        target += timedelta(days=1)
    return target


async def run_schedule(jobs: Jobs) -> None:
    while True:
        now = datetime.now(TZ)
        await asyncio.sleep((next_run_at(now) - now).total_seconds())
        if not jobs.start("daily"):
            log.warning("previous daily sync still running at the scheduled time")
