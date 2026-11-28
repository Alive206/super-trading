from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)

CODE_OK = 0
CODE_BAD_REQUEST = 40000
CODE_UNAUTHORIZED = 40100
CODE_NOT_FOUND = 40400
CODE_CONFLICT = 40900
CODE_INTERNAL = 50000


class AppError(Exception):
    def __init__(self, http_status: int, code: int, msg: str) -> None:
        super().__init__(msg)
        self.http_status = http_status
        self.code = code
        self.msg = msg


def ok(data: Any) -> dict[str, Any]:
    return {"code": CODE_OK, "msg": "ok", "data": data}


def _envelope(code: int, msg: str) -> dict[str, Any]:
    return {"code": code, "msg": msg, "data": None}


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(_envelope(exc.code, exc.msg), status_code=exc.http_status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        msg = f"参数错误: {loc}" if loc else "参数错误"
        return JSONResponse(_envelope(CODE_BAD_REQUEST, msg), status_code=400)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            return JSONResponse(_envelope(CODE_NOT_FOUND, "资源不存在"), status_code=404)
        if exc.status_code == 405:
            return JSONResponse(_envelope(CODE_BAD_REQUEST, "请求方法不允许"), status_code=405)
        return JSONResponse(_envelope(CODE_INTERNAL, "服务内部错误"), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unknown(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(_envelope(CODE_INTERNAL, "服务内部错误"), status_code=500)
