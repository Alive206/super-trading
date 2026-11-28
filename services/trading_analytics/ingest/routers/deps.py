from typing import cast

from fastapi import Request

from ingest.scheduler.jobs import Jobs
from shared.db import Pool


def get_pool(request: Request) -> Pool:
    return cast(Pool, request.app.state.pool)


def get_jobs(request: Request) -> Jobs:
    return cast(Jobs, request.app.state.jobs)
