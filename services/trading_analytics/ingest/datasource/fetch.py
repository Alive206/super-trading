from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any, TypeVar

from ingest.datasource.errors import SourceDisabledError, SourceError, SourceRateLimitedError

log = logging.getLogger(__name__)

T = TypeVar("T")

DEFAULT_TIMEOUT = 20.0
DEFAULT_RETRIES = 2


async def call_with_retry(
    fn: Callable[..., T],
    *args: Any,
    timeout: float = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
    label: str = "",
) -> T:
    """Run a blocking source call in a thread with a timeout and bounded retries.

    Only errors and timeouts are retried. An empty result is returned as-is.
    """
    name = label or getattr(fn, "__name__", "source")
    attempt = 0
    while True:
        try:
            return await asyncio.wait_for(asyncio.to_thread(fn, *args), timeout=timeout)
        except (SourceDisabledError, SourceRateLimitedError):
            raise
        except (SourceError, TimeoutError) as exc:
            if attempt >= retries:
                raise SourceError(f"{name} failed after {attempt + 1} attempts: {exc}") from exc
            attempt += 1
            log.warning("%s attempt %d failed, retrying: %s", name, attempt, exc)
            await asyncio.sleep(attempt)
