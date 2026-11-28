"""Shared-secret check for /internal/* routes.

traefik strips client-supplied identity headers and sets X-Internal-Secret before forwarding.
A request without the matching secret is rejected, so a client that reaches a service directly
cannot forge X-User-Id.

/healthz is not covered: it is an unauthenticated liveness probe.
"""

from __future__ import annotations

import hmac

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

HEADER_SECRET = "X-Internal-Secret"
CODE_UNAUTHORIZED = 40100


def install_internal_auth(app: FastAPI, secret: str) -> None:
    expected = secret.encode()

    @app.middleware("http")
    async def _require_internal_secret(request: Request, call_next):  # type: ignore[no-untyped-def]
        if request.url.path.startswith("/internal/"):
            got = request.headers.get(HEADER_SECRET, "").encode()
            # An empty configured secret rejects everything, so a missing setting
            # never opens the API.
            if not expected or not hmac.compare_digest(got, expected):
                return JSONResponse(
                    {"code": CODE_UNAUTHORIZED, "msg": "未授权的内部请求", "data": None},
                    status_code=401,
                )
        return await call_next(request)
