"""Client for the user service's internal read-only endpoints.

Only GET endpoints. The agent never writes to user data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agent.clients.base import ServiceClient, UpstreamError

HTTP_CONFLICT = 409


class NoLLMConfigError(Exception):
    """Neither the user nor the system default has an API key."""


class UserConfigInvalid(Exception):
    """user returned a payload that does not match the contract."""


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    # repr=False keeps the key out of logs, tracebacks and debug output.
    api_key: str = field(repr=False)
    model_main: str
    model_fast: str
    source: str
    api_protocol: str = "openai-responses"


def _required(data: Any, key: str) -> str:
    if not isinstance(data, dict) or not isinstance(data.get(key), str):
        raise UserConfigInvalid(f"field {key} missing or not a string")
    return str(data[key])


def _headers(user_id: int, request_id: str) -> dict[str, str]:
    headers = {"X-User-Id": str(user_id)}
    if request_id:
        headers["X-Request-Id"] = request_id
    return headers


class UserClient:
    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def notification_contact(self, user_id: int, request_id: str) -> dict[str, Any]:
        data = await self._client.get("/internal/account/notification-contact",
                                      headers=_headers(user_id, request_id))
        if not isinstance(data, dict):
            raise UserConfigInvalid("invalid notification contact")
        return data

    async def effective_llm_config(self, user_id: int, request_id: str) -> LLMConfig:
        try:
            data = await self._client.get(
                "/internal/account/llm-config/effective",
                headers=_headers(user_id, request_id),
            )
        except UpstreamError as exc:
            if exc.status == HTTP_CONFLICT:
                raise NoLLMConfigError from exc
            raise
        return LLMConfig(
            base_url=_required(data, "baseUrl"),
            api_key=_required(data, "apiKey"),
            api_protocol=data.get("apiProtocol", "openai-responses"),
            model_main=_required(data, "modelMain"),
            model_fast=_required(data, "modelFast"),
            source=_required(data, "source"),
        )

    async def watchlist(self, user_id: int, request_id: str) -> list[str]:
        data = await self._client.get(
            "/internal/account/watchlist",
            headers=_headers(user_id, request_id),
        )
        if not isinstance(data, dict) or not isinstance(data.get("symbols"), list):
            raise UserConfigInvalid("watchlist payload has no symbols list")
        return [str(s) for s in data["symbols"]]
