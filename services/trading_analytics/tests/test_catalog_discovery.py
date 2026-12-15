from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import FastAPI

from agent.clients.catalog import fetch_available_models, models_url
from agent.clients.user import LLMConfig
from agent.routers.runs import build_router
from shared.http import install_handlers


@pytest.mark.parametrize(
    "base", ["https://example.com", "https://example.com/", "https://example.com/v1/"]
)
def test_openai_catalog_uses_v1_models(base: str) -> None:
    assert models_url(base, "openai-responses") == "https://example.com/v1/models"


async def test_provider_get_auth_and_catalog_parsing() -> None:
    config = LLMConfig("https://example.com/v1", "catalog-test-secret", "", "", "preview")

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.method == "GET"
        assert req.url.path == "/v1/models"
        assert req.headers["Authorization"] == "Bearer catalog-test-secret"
        return httpx.Response(
            200, json={"data": [{"id": "model-a"}, {"id": "model-a"}, {"id": "model-b"}]}
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with (
        patch("agent.clients.catalog.check_base_url"),
        patch("agent.clients.catalog.httpx.AsyncClient", return_value=client),
    ):
        result = await fetch_available_models(config)
    assert result == [
        {"name": "model-a", "model": "model-a"},
        {"name": "model-b", "model": "model-b"},
    ]


async def test_discovery_preview_saved_key_destination_and_auth() -> None:
    app = FastAPI()
    install_handlers(app)
    app.include_router(build_router(AsyncMock(), AsyncMock()))
    user = AsyncMock()
    user.effective_llm_config.return_value = LLMConfig(
        "https://example.com/v1", "saved-secret", "", "", "user"
    )
    app.state.user_client = user
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        body = {"baseUrl": "https://example.com/v1", "apiKey": "new-secret"}
        assert (await client.post("/internal/agent/models", json=body)).status_code == 401
        with patch(
            "agent.routers.runs.fetch_available_models",
            new=AsyncMock(return_value=[{"name": "A", "model": "a"}]),
        ) as fetch:
            response = await client.post(
                "/internal/agent/models", json=body, headers={"X-User-Id": "7"}
            )
            assert response.status_code == 200
            assert fetch.await_args is not None
            assert fetch.await_args.args[0].api_key == "new-secret"
            user.effective_llm_config.assert_not_awaited()
            assert "secret" not in response.text
            body["apiKey"] = ""
            response = await client.post(
                "/internal/agent/models", json=body, headers={"X-User-Id": "7"}
            )
            assert response.status_code == 200
            assert fetch.await_args is not None
            assert fetch.await_args.args[0].api_key == "saved-secret"
            body["baseUrl"] = "https://another.example/v1"
            response = await client.post(
                "/internal/agent/models", json=body, headers={"X-User-Id": "7"}
            )
            assert response.status_code == 400
            assert fetch.await_count == 2
