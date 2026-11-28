"""SSRF checks on the LLM base_url. Resolution is injected, so no DNS lookups happen."""

from __future__ import annotations

import socket

import pytest

from agent.clients.llm import UnsafeBaseURL, build_chat_model, check_base_url
from agent.clients.user import LLMConfig


def _resolver(addr: str):  # type: ignore[no-untyped-def]
    def resolve(host: str, port: int, **_: object) -> list[tuple[object, ...]]:
        family = socket.AF_INET6 if ":" in addr else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (addr, port))]

    return resolve


def test_public_https_host_is_allowed() -> None:
    check_base_url("https://api.example.com/v1", resolve=_resolver("93.184.216.34"))


def test_public_http_host_is_allowed() -> None:
    check_base_url("http://liuyi.live:8080/v1", resolve=_resolver("93.184.216.34"))


def test_http_hostname_resolving_to_private_is_still_rejected() -> None:
    with pytest.raises(UnsafeBaseURL):
        check_base_url("http://evil.example.com/v1", resolve=_resolver("10.0.0.5"))


def test_http_literal_private_address_is_still_rejected() -> None:
    with pytest.raises(UnsafeBaseURL):
        check_base_url("http://169.254.169.254/latest", resolve=_resolver("93.184.216.34"))


@pytest.mark.parametrize("url", [
    "ftp://api.example.com",
    "file:///etc/passwd",
    "https://user:pass@api.example.com/v1",  # userinfo
    "https:///no-host",
])
def test_rejects_bad_scheme_or_userinfo(url: str) -> None:
    with pytest.raises(UnsafeBaseURL):
        check_base_url(url, resolve=_resolver("93.184.216.34"))


@pytest.mark.parametrize("literal", [
    "https://127.0.0.1/v1",
    "https://10.0.0.5/v1",
    "https://192.168.1.1/v1",
    "https://169.254.169.254/latest",  # cloud metadata
    "https://[::1]/v1",
    "https://0.0.0.0/v1",
])
def test_rejects_private_literal_addresses(literal: str) -> None:
    with pytest.raises(UnsafeBaseURL, match="非公网"):
        check_base_url(literal, resolve=_resolver("93.184.216.34"))


@pytest.mark.parametrize("private", ["127.0.0.1", "10.1.2.3", "169.254.169.254", "172.16.0.9"])
def test_rejects_hostname_resolving_to_private(private: str) -> None:
    with pytest.raises(UnsafeBaseURL, match="解析到非公网"):
        check_base_url("https://evil.example.com/v1", resolve=_resolver(private))


def test_one_private_record_among_public_is_rejected() -> None:
    def resolve(host: str, port: int, **_: object) -> list[tuple[object, ...]]:
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.7", port)),
        ]

    with pytest.raises(UnsafeBaseURL, match="解析到非公网"):
        check_base_url("https://mixed.example.com/v1", resolve=resolve)


def test_unresolvable_host_is_rejected() -> None:
    def resolve(host: str, port: int, **_: object) -> list[tuple[object, ...]]:
        raise socket.gaierror("no such host")

    with pytest.raises(UnsafeBaseURL, match="无法解析"):
        check_base_url("https://nope.example.com/v1", resolve=resolve)


def test_empty_base_url_is_rejected() -> None:
    with pytest.raises(UnsafeBaseURL, match="未配置"):
        check_base_url("", resolve=_resolver("93.184.216.34"))


def test_build_chat_model_keeps_key_inside_model_not_in_repr() -> None:
    cfg = LLMConfig(base_url="https://api.example.com/v1", api_key="sk-KEY-MARKER-55",
                    model_main="m", model_fast="f", source="user")
    model = build_chat_model(cfg, "m", resolve=_resolver("93.184.216.34"))
    assert model.model_name == "m"
    assert "sk-KEY-MARKER-55" not in repr(model)
