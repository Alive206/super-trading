"""Outbound LLM endpoint checks and chat model construction.

base_url comes from user input, so it is an SSRF surface. Before any request:
- scheme must be http or https (http is allowed because some user-run endpoints serve plain HTTP);
- no userinfo in the URL;
- every resolved address must be public (not private, loopback, link-local, multicast,
  reserved or unspecified).

Known gap: the check runs once when the model is built. A hostname that resolves to a
public address now and a private one later (DNS rebinding) is not caught by this check.
Closing that gap needs a transport that connects by the checked IP.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from langchain_openai import ChatOpenAI

from agent.clients.user import LLMConfig

LLM_REQUEST_TIMEOUT_SECONDS = 60.0
LLM_SDK_RETRIES = 0

Resolver = Callable[..., list[tuple[Any, ...]]]


class UnsafeBaseURL(ValueError):
    """base_url fails the outbound safety rules. The message says which rule failed."""


def _is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def check_base_url(url: str, resolve: Resolver = socket.getaddrinfo) -> None:
    if not url:
        raise UnsafeBaseURL("base_url 未配置")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeBaseURL("base_url 必须是 http 或 https")
    if parts.username is not None or parts.password is not None:
        raise UnsafeBaseURL("base_url 不允许包含用户名或密码")
    host = parts.hostname
    if not host:
        raise UnsafeBaseURL("base_url 缺少主机名")

    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not _is_public(literal):
            raise UnsafeBaseURL("base_url 指向非公网地址")
        return

    try:
        default_port = 443 if parts.scheme == "https" else 80
        infos = resolve(host, parts.port or default_port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise UnsafeBaseURL("base_url 无法解析") from exc
    if not infos:
        raise UnsafeBaseURL("base_url 无法解析")
    for info in infos:
        sockaddr: tuple[Any, ...] = info[4]
        address = sockaddr[0]
        if not isinstance(address, str):
            raise UnsafeBaseURL("base_url 解析结果无效")
        if not _is_public(ipaddress.ip_address(address)):
            raise UnsafeBaseURL("base_url 解析到非公网地址")


def build_chat_model(
    config: LLMConfig, model: str, *, resolve: Resolver = socket.getaddrinfo
) -> ChatOpenAI:
    """Build a chat model from the effective config. The API key stays inside the model object.

    The key is never written into graph state, config or logs.
    """
    check_base_url(config.base_url, resolve=resolve)
    if not model:
        raise ValueError("model name is empty")
    return ChatOpenAI(
        model=model,
        api_key=config.api_key,  # type: ignore[arg-type]
        base_url=config.base_url,
        timeout=LLM_REQUEST_TIMEOUT_SECONDS,
        max_retries=LLM_SDK_RETRIES,
        max_completion_tokens=4096,
        use_responses_api=True,
        output_version="responses/v1",
        store=False,
    )
