"""Fetch model identifiers from the user's configured OpenAI compatible endpoint."""

from __future__ import annotations

import asyncio
import json
from urllib.parse import urlsplit, urlunsplit

import httpx

from agent.clients.llm import check_base_url
from agent.clients.user import LLMConfig

MAX_CATALOG_BYTES = 1_000_000
MAX_CATALOG_MODELS = 100
CATALOG_TIMEOUT_SECONDS = 8.0


def models_url(base_url: str, protocol: str) -> str:
    parts = urlsplit(base_url)
    if parts.query or parts.fragment:
        raise ValueError("base_url 不允许包含查询参数或 fragment")
    if protocol == "anthropic-messages":
        prefix = parts.path.rstrip("/").removesuffix("/v1")
        return urlunsplit((parts.scheme, parts.netloc, prefix + "/v1/models", "", ""))
    if protocol == "gemini-api":
        prefix = parts.path.rstrip("/").removesuffix("/v1beta")
        return urlunsplit((parts.scheme, parts.netloc, prefix + "/v1beta/models", "", ""))
    prefix = parts.path.rstrip("/")
    if not prefix:
        prefix = "/v1"
    path = prefix + "/models"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def parse_catalog(payload: object) -> list[dict[str, str]]:
    if not isinstance(payload, dict):
        raise ValueError("invalid model catalog")
    raw = payload.get("data", payload.get("models", []))
    if raw == [] and isinstance(payload.get("models"), list):
        raw = payload["models"]
    if not isinstance(raw, list):
        raise ValueError("invalid model catalog")
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        model_id = item.get("id") or item.get("model") or item.get("name")
        if not isinstance(model_id, str):
            continue
        model_id = model_id.strip()
        if model_id.startswith("models/"):
            model_id = model_id.removeprefix("models/")
        if not model_id or len(model_id) > 100 or model_id in seen:
            continue
        methods = item.get("supportedGenerationMethods")
        if isinstance(methods, list) and "generateContent" not in methods:
            continue
        label = item.get("displayName") or item.get("display_name") or item.get("name") or model_id
        if not isinstance(label, str) or not label.strip():
            label = model_id
        result.append({"name": label.strip()[:100], "model": model_id})
        seen.add(model_id)
        if len(result) >= MAX_CATALOG_MODELS:
            break
    return result


async def fetch_available_models(config: LLMConfig) -> list[dict[str, str]]:
    """Fetch the configured endpoint's model IDs without exposing its API key."""
    try:
        await asyncio.to_thread(check_base_url, config.base_url)
    except (OSError, ValueError) as exc:
        raise ValueError(str(exc)) from None

    url = models_url(config.base_url, config.api_protocol)
    timeout = httpx.Timeout(CATALOG_TIMEOUT_SECONDS)
    headers = {"Authorization": f"Bearer {config.api_key}"}
    if config.api_protocol == "anthropic-messages":
        headers = {"x-api-key": config.api_key, "anthropic-version": "2023-06-01"}
    elif config.api_protocol == "gemini-api":
        headers = {"x-goog-api-key": config.api_key}
    async with (
        asyncio.timeout(CATALOG_TIMEOUT_SECONDS),
        httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client,
        client.stream("GET", url, headers=headers) as response,
    ):
        if response.status_code < 200 or response.status_code >= 300:
            raise RuntimeError("provider rejected model catalog request")
        content = bytearray()
        async for chunk in response.aiter_bytes():
            content.extend(chunk)
            if len(content) > MAX_CATALOG_BYTES:
                raise RuntimeError("model catalog response is too large")
    try:
        payload = json.loads(content)
        return parse_catalog(payload)
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        raise RuntimeError("provider returned an invalid model catalog") from exc
