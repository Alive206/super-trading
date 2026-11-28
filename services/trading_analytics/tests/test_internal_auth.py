"""X-Internal-Secret gate on /internal/* routes."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from shared.internal_auth import HEADER_SECRET, install_internal_auth


def _app(secret: str) -> TestClient:
    app = FastAPI()
    install_internal_auth(app, secret)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "up"}

    @app.get("/internal/market/ping")
    async def ping() -> dict[str, str]:
        return {"status": "pong"}

    return TestClient(app)


def test_internal_route_requires_matching_secret() -> None:
    client = _app("s3cret")
    assert client.get("/internal/market/ping").status_code == 401
    assert client.get("/internal/market/ping", headers={HEADER_SECRET: "wrong"}).status_code == 401
    ok = client.get("/internal/market/ping", headers={HEADER_SECRET: "s3cret"})
    assert ok.status_code == 200
    assert ok.json() == {"status": "pong"}


def test_healthz_is_open() -> None:
    assert _app("s3cret").get("/healthz").status_code == 200


def test_empty_configured_secret_rejects_everything() -> None:
    client = _app("")
    assert client.get("/internal/market/ping", headers={HEADER_SECRET: ""}).status_code == 401
