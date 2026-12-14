"""Shared HTTP client for calling internal Go and Python services.

Rules from AGENTS.md section 5.5:
- Account queries use 5s; market queries share 60s including retries.
- Only idempotent GET is retried, at most 2 retries (3 attempts total).
- X-Request-Id is passed through for cross-service tracing.
- Addresses come from discovery; etcd is never queried on the request path.

Response bodies are never logged: some carry API keys.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Protocol

import httpx

log = logging.getLogger(__name__)

QUERY_TIMEOUT_SECONDS = 5.0
MAX_GET_RETRIES = 2


class AddressSource(Protocol):
    def next(self) -> str | None: ...


class UpstreamUnavailable(Exception):
    """No healthy instance, or the transport failed on every attempt."""


class UpstreamError(Exception):
    """The upstream answered with an error. The message never includes the response body."""

    def __init__(self, status: int, code: int, msg: str) -> None:
        super().__init__(f"upstream status={status} code={code} msg={msg}")
        self.status = status
        self.code = code
        self.msg = msg


class ServiceClient:
    def __init__(
        self,
        service: str,
        source: AddressSource,
        *,
        timeout: float = QUERY_TIMEOUT_SECONDS,
        retries: int = MAX_GET_RETRIES,
        backoff: float = 0.2,
        transport: httpx.AsyncBaseTransport | None = None,
        internal_secret: str = "",
        total_timeout: float | None = None,
    ) -> None:
        self._service = service
        self._source = source
        self._retries = retries
        self._backoff = backoff
        self._total_timeout = total_timeout
        # 每次调用下游都带共享密钥。内部接口对不带密钥的请求一律 401。
        # 密钥只放在请求头里，不写入日志，也不进入异常信息。
        headers = {"X-Internal-Secret": internal_secret} if internal_secret else {}
        self._http = httpx.AsyncClient(timeout=timeout, transport=transport, headers=headers)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def post(
        self, path: str, *, body: dict[str, Any], headers: dict[str, str] | None = None
    ) -> Any:
        """Internal read-only computations use POST for bounded structured rules; never retry."""
        addr = self._source.next()
        if addr is None:
            raise UpstreamUnavailable(f"{self._service}: no healthy instance")
        async with asyncio.timeout(self._total_timeout):
            return _unwrap(
                await self._http.post(f"http://{addr}{path}", json=body, headers=headers)
            )

    async def get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        async with asyncio.timeout(self._total_timeout):
            return await self._get(path, params=params, headers=headers)

    async def _get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None,
        headers: dict[str, str] | None,
    ) -> Any:
        """GET and return the envelope's data field.

        Transport errors and 5xx responses are retried. 4xx responses are not: they are final.
        """
        attempts = 1 + self._retries
        last: Exception | None = None
        for attempt in range(1, attempts + 1):
            addr = self._source.next()
            if addr is None:
                raise UpstreamUnavailable(f"{self._service}: no healthy instance")
            try:
                resp = await self._http.get(f"http://{addr}{path}", params=params, headers=headers)
            except httpx.TransportError as exc:
                last = exc
                log.warning(
                    "%s GET %s attempt %d: transport error %s",
                    self._service,
                    path,
                    attempt,
                    type(exc).__name__,
                )
            else:
                if resp.status_code < 500:
                    return _unwrap(resp)
                if resp.status_code == 503:
                    try:
                        limited = resp.json().get("code") == 50301
                    except (ValueError, AttributeError):
                        limited = False
                    if limited:
                        return _unwrap(resp)  # Explicit provider cooldown: do not retry.
                last = UpstreamError(resp.status_code, -1, "server error")
                log.warning(
                    "%s GET %s attempt %d: status %d",
                    self._service,
                    path,
                    attempt,
                    resp.status_code,
                )
            if attempt < attempts:
                await asyncio.sleep(self._backoff * attempt)
        raise UpstreamUnavailable(
            f"{self._service}: GET {path} failed after {attempts} attempts"
        ) from last


def _unwrap(resp: httpx.Response) -> Any:
    try:
        body = resp.json()
    except ValueError as exc:
        raise UpstreamError(resp.status_code, -1, "response is not an envelope") from exc
    if not isinstance(body, dict):
        raise UpstreamError(resp.status_code, -1, "response is not an envelope")
    code = int(body.get("code", -1))
    if resp.status_code >= 400 or code != 0:
        raise UpstreamError(resp.status_code, code, str(body.get("msg", "")))
    return body.get("data")
