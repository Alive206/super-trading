from __future__ import annotations

import asyncio
import sys
from typing import Any, Protocol

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

if sys.platform == "win32":
    # psycopg async cannot run on the default Proactor loop.
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

Pool = AsyncConnectionPool[AsyncConnection[Any]]


def create_pool(dsn: str, max_size: int = 10) -> Pool:
    return AsyncConnectionPool(
        conninfo=dsn,
        min_size=1,
        max_size=max_size,
        open=False,
        timeout=10,
    )


class Connectable(Protocol):
    """Anything that hands out a connection context manager. A real pool and test doubles both fit.

    Callers that only need connections depend on this, not on the concrete pool class.
    """

    def connection(self) -> Any: ...
