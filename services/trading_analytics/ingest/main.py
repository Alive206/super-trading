from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import APIRouter, FastAPI, Request

from ingest.routers import calendar, insights, screening, stocks, workspace
from ingest.routers import news as news_router
from ingest.routers.deps import get_jobs
from ingest.scheduler.clock import run_schedule
from ingest.scheduler.jobs import Jobs
from ingest.services.realtime import RealtimePublisher
from shared.db import create_pool
from shared.discovery import EtcdDiscovery
from shared.http import AppError, install_handlers, ok
from shared.internal_auth import install_internal_auth
from shared.registry import EtcdRegistrar
from shared.settings import settings
from shared.timeouts import MARKET_SOURCE_SECONDS

log = logging.getLogger(__name__)

SERVICE_NAME = "ingest"
CODE_CONFLICT = 40900

health = APIRouter()
jobs_router = APIRouter(prefix="/internal/jobs")


@health.get("/healthz")
async def healthz() -> dict[str, Any]:
    return ok({"status": "up", "marketSourceTimeoutSeconds": MARKET_SOURCE_SECONDS,
               "strategyScreening": True})


@jobs_router.get("")
async def list_jobs(request: Request) -> dict[str, Any]:
    return ok({"running": get_jobs(request).running()})


@jobs_router.post("/backfill")
async def start_backfill(request: Request) -> dict[str, Any]:
    started = get_jobs(request).start("backfill")
    if not started:
        raise AppError(409, CODE_CONFLICT, "回填任务正在运行")
    return ok({"started": True})


@jobs_router.post("/backfill/ensure")
async def ensure_backfill(request: Request) -> dict[str, Any]:
    """Start the shared full market warmup unless one is already running."""
    jobs = get_jobs(request)
    running = jobs.running()
    if "daily" in running:
        return ok({"started": False, "running": False, "dailySyncRunning": True})
    started = jobs.start("backfill")
    return ok({"started": started, "running": True})


@jobs_router.post("/daily")
async def start_daily(request: Request) -> dict[str, Any]:
    started = get_jobs(request).start("daily")
    if not started:
        raise AppError(409, CODE_CONFLICT, "日更任务正在运行")
    return ok({"started": True})


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    pool = create_pool(settings.dsn)
    await pool.open()
    jobs = Jobs(pool, settings.ingest_fetch_concurrency)
    registrar = EtcdRegistrar(
        settings.etcd_endpoints, service=SERVICE_NAME, value=settings.ingest_advertise
    )
    app.state.pool = pool
    app.state.jobs = jobs
    await asyncio.to_thread(registrar.start)
    discovery = EtcdDiscovery(settings.etcd_endpoints, "account_center")
    await asyncio.to_thread(discovery.start)
    client = httpx.AsyncClient(
        timeout=5, headers={"X-Internal-Secret": settings.internal_secret}, trust_env=False
    )
    publisher = asyncio.create_task(
        RealtimePublisher(pool, discovery, client).run(), name="ingest-realtime"
    )
    scheduler = asyncio.create_task(run_schedule(jobs), name="ingest-scheduler")
    try:
        yield
    finally:
        scheduler.cancel()
        publisher.cancel()
        await asyncio.gather(scheduler, publisher, return_exceptions=True)
        await client.aclose()
        await asyncio.to_thread(discovery.stop)
        await jobs.stop()
        await asyncio.to_thread(registrar.stop)
        await pool.close()


def create_app() -> FastAPI:
    app = FastAPI(title="ingest", lifespan=lifespan)
    install_handlers(app)
    install_internal_auth(app, settings.internal_secret)
    app.include_router(health)
    app.include_router(stocks.router)
    app.include_router(calendar.router)
    app.include_router(screening.router)
    app.include_router(insights.router)
    app.include_router(workspace.router)
    app.include_router(news_router.router)
    app.include_router(jobs_router)
    return app


app = create_app()
