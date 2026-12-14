"""Agent service entrypoint.

Startup order matters:
1. open the database pool;
2. set up the LangGraph Postgres checkpointer (creates its four unprefixed tables);
3. mark runs left over from a previous process as interrupted, freeing their conversation slots;
4. register in etcd and start serving.

Shutdown reverses it. Runs still executing are cancelled, and each one records a final status.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from agent.clients.base import ServiceClient
from agent.clients.ingest import IngestClient
from agent.clients.user import UserClient
from agent.routers.runs import build_router
from agent.routers.strategies import build_router as build_strategy_router
from agent.services.runner import RunDeps, execute
from agent.store import runs, strategies
from agent.strategies.mail import mail_worker
from agent.strategies.service import StrategyService
from shared.db import create_pool
from shared.discovery import EtcdDiscovery
from shared.http import install_handlers, ok
from shared.internal_auth import install_internal_auth
from shared.registry import EtcdRegistrar
from shared.settings import settings
from shared.timeouts import MARKET_QUERY_SECONDS

log = logging.getLogger(__name__)

SERVICE_NAME = "agent"

if sys.platform == "win32":
    # psycopg async needs the Selector loop. shared/db.py sets this on import. Set it here too,
    # so the policy is in place before the server's loop is created.
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


class RunStarter:
    """Starts each run as a background task and keeps a reference, so the task is not collected."""

    def __init__(self, deps: RunDeps) -> None:
        self._deps = deps
        self._tasks: set[asyncio.Task[None]] = set()

    def start(self, run: runs.RunRecord) -> None:
        task = asyncio.create_task(execute(self._deps, run), name=f"run-{run.id}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def cancel_all(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with AsyncExitStack() as stack:
        pool = create_pool(settings.dsn)
        await pool.open()
        stack.push_async_callback(pool.close)

        checkpointer = await stack.enter_async_context(
            AsyncPostgresSaver.from_conn_string(settings.dsn)
        )
        await checkpointer.setup()

        stale = await runs.interrupt_stale_runs(pool)
        if stale:
            log.warning("marked %d run(s) left by a previous process as interrupted", stale)

        account_center_source = EtcdDiscovery(settings.etcd_endpoints, "account_center").start()
        ingest_source = EtcdDiscovery(settings.etcd_endpoints, "ingest").start()
        stack.callback(account_center_source.stop)
        stack.callback(ingest_source.stop)

        secret = settings.internal_secret
        account_center_client = ServiceClient(
            "account_center", account_center_source, internal_secret=secret
        )
        ingest_client = ServiceClient(
            "ingest", ingest_source, internal_secret=secret,
            timeout=MARKET_QUERY_SECONDS, total_timeout=MARKET_QUERY_SECONDS,
        )
        stack.push_async_callback(account_center_client.aclose)
        stack.push_async_callback(ingest_client.aclose)

        deps = RunDeps(
            pool=pool,
            user=UserClient(account_center_client),
            ingest=IngestClient(ingest_client),
            checkpointer=checkpointer,
        )
        starter = RunStarter(deps)
        stack.push_async_callback(starter.cancel_all)
        app.state.pool = pool
        app.state.starter = starter
        app.state.user_client = deps.user
        await strategies.recover(pool)
        service = StrategyService(deps)
        tasks = [
            asyncio.create_task(service.scheduler(), name="strategy-scheduler"),
            asyncio.create_task(mail_worker(pool, deps.user), name="strategy-mail"),
            *[asyncio.create_task(service.worker(), name=f"strategy-worker-{i}") for i in range(2)],
        ]

        async def stop_strategies() -> None:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

        stack.push_async_callback(stop_strategies)

        registrar = EtcdRegistrar(
            settings.etcd_endpoints, service=SERVICE_NAME, value=settings.agent_advertise
        )
        registrar.start()
        stack.callback(registrar.stop)

        yield


def create_app() -> FastAPI:
    app = FastAPI(title="agent", lifespan=lifespan)
    install_handlers(app)
    install_internal_auth(app, settings.internal_secret)

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return ok(
            {
                "status": "up",
                "protocol": "responses/v1",
                "chartTools": True,
                "eventProjection": 1,
                "architecture": "react",
                "strategies": True,
                "simpleStrategyCreation": True,
                "forecastSummary": True,
                "marketQueryTimeoutSeconds": MARKET_QUERY_SECONDS,
                "subgraphs": ["technical", "strategy_compile", "strategy_execution"],
            }
        )

    app.include_router(build_router(_PoolRef(app), _StarterRef(app)))
    app.include_router(build_strategy_router(_PoolRef(app), _UserRef(app)))
    return app


class _PoolRef:
    """Reads the pool created in lifespan. Routes call connection(); they never hold the pool."""

    def __init__(self, app: FastAPI) -> None:
        self._app = app

    def connection(self) -> Any:
        return self._app.state.pool.connection()


class _UserRef(UserClient):
    def __init__(self, app: FastAPI) -> None:
        self._app = app

    async def notification_contact(self, user_id: int, request_id: str) -> dict[str, Any]:
        return await self._app.state.user_client.notification_contact(user_id, request_id)  # type: ignore[no-any-return]


class _StarterRef:
    """Reads the run starter created in lifespan."""

    def __init__(self, app: FastAPI) -> None:
        self._app = app

    def start(self, run: runs.RunRecord) -> None:
        self._app.state.starter.start(run)


app = create_app()
