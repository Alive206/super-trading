"""Client tests. httpx.MockTransport stands in for the network, so retries and status handling run
for real without any socket."""

from __future__ import annotations

import httpx
import pytest

from agent.clients.base import ServiceClient, UpstreamError, UpstreamUnavailable
from agent.clients.user import NoLLMConfigError, UserClient


class FixedSource:
    def __init__(self, addrs: list[str]) -> None:
        self._addrs = addrs
        self._i = 0

    def next(self) -> str | None:
        if not self._addrs:
            return None
        addr = self._addrs[self._i % len(self._addrs)]
        self._i += 1
        return addr


async def test_explicit_source_rate_limit_is_not_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503, json={"code": 50301, "msg": "限流", "data": None})

    client = _client(httpx.MockTransport(handler))
    try:
        with pytest.raises(UpstreamError) as error:
            await client.get("/fund-flow")
        assert error.value.code == 50301
        assert calls == 1
    finally:
        await client.aclose()


async def test_structured_read_post_passes_headers_and_never_retries() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.method == "POST"
        assert request.headers["x-request-id"] == "screen-test"
        assert request.headers["x-internal-secret"] == "isolated-secret"
        return httpx.Response(503, json={"code": 50300, "msg": "unavailable"})

    client = ServiceClient(
        "ingest",
        FixedSource(["127.0.0.1:8101"]),
        internal_secret="isolated-secret",
        transport=httpx.MockTransport(handler),
    )
    try:
        with pytest.raises(UpstreamError):
            await client.post(
                "/internal/market/screen",
                body={"definition": {}},
                headers={"X-Request-Id": "screen-test"},
            )
        assert len(seen) == 1
    finally:
        await client.aclose()


def _client(
    handler: httpx.MockTransport, addrs: list[str] | None = None, retries: int = 2
) -> ServiceClient:
    return ServiceClient(
        "account_center",
        FixedSource(addrs or ["10.0.0.1:8881"]),
        retries=retries,
        backoff=0,
        transport=handler,
    )


def _ok(data: object) -> httpx.Response:
    return httpx.Response(200, json={"code": 0, "msg": "ok", "data": data})


async def test_get_returns_envelope_data_and_passes_headers() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["x-user-id"] = request.headers["x-user-id"]
        seen["x-request-id"] = request.headers["x-request-id"]
        seen["url"] = str(request.url)
        return _ok({"symbols": ["600519.SH"]})

    svc = _client(httpx.MockTransport(handler))
    user = UserClient(svc)
    got = await user.watchlist(42, "req-1")

    assert got == ["600519.SH"]
    assert seen["x-user-id"] == "42"
    assert seen["x-request-id"] == "req-1"
    assert seen["url"] == "http://10.0.0.1:8881/internal/account/watchlist"
    await svc.aclose()


async def test_retries_5xx_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503)
        return _ok({"symbols": []})

    svc = _client(httpx.MockTransport(handler), retries=2)
    assert await UserClient(svc).watchlist(1, "") == []
    assert calls["n"] == 3
    await svc.aclose()


async def test_gives_up_after_retry_budget() -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500)

    svc = _client(httpx.MockTransport(handler), retries=2)
    with pytest.raises(UpstreamUnavailable):
        await UserClient(svc).watchlist(1, "")
    assert calls["n"] == 3  # 1 attempt + 2 retries, never more
    await svc.aclose()


async def test_4xx_is_not_retried() -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(400, json={"code": 40000, "msg": "bad", "data": None})

    svc = _client(httpx.MockTransport(handler), retries=2)
    with pytest.raises(UpstreamError) as info:
        await UserClient(svc).watchlist(1, "")
    assert info.value.status == 400
    assert calls["n"] == 1
    await svc.aclose()


async def test_transport_error_is_retried() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("refused", request=request)
        return _ok({"symbols": ["000001.SZ"]})

    svc = _client(httpx.MockTransport(handler), retries=2)
    assert await UserClient(svc).watchlist(1, "") == ["000001.SZ"]
    assert calls["n"] == 2
    await svc.aclose()


async def test_no_healthy_instance_is_unavailable_without_network() -> None:
    svc = ServiceClient(
        "account_center",
        FixedSource([]),
        backoff=0,
        transport=httpx.MockTransport(lambda r: _ok({})),
    )
    with pytest.raises(UpstreamUnavailable, match="no healthy instance"):
        await UserClient(svc).watchlist(1, "")
    await svc.aclose()


async def test_effective_config_409_maps_to_no_config() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(409, json={"code": 40900, "msg": "未配置模型", "data": None})

    svc = _client(httpx.MockTransport(handler))
    with pytest.raises(NoLLMConfigError):
        await UserClient(svc).effective_llm_config(1, "")
    await svc.aclose()


async def test_effective_config_parses_contract_fields() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return _ok(
            {
                "baseUrl": "https://api.example.com/v1",
                "apiKey": "sk-test",
                "modelMain": "m1",
                "modelFast": "m2",
                "source": "user",
            }
        )

    svc = _client(httpx.MockTransport(handler))
    cfg = await UserClient(svc).effective_llm_config(1, "")
    assert cfg.base_url == "https://api.example.com/v1"
    assert cfg.model_main == "m1" and cfg.model_fast == "m2"
    assert cfg.source == "user"
    await svc.aclose()


async def test_api_key_is_not_in_repr() -> None:
    # A key that leaks into repr would reach logs and tracebacks.
    from agent.clients.user import LLMConfig

    cfg = LLMConfig(
        base_url="https://x",
        api_key="sk-SECRET-VALUE",
        model_main="m",
        model_fast="f",
        source="user",
    )
    assert "sk-SECRET-VALUE" not in repr(cfg)
