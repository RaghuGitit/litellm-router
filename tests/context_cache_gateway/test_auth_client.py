from __future__ import annotations

import asyncio
import logging

import httpx
import pytest

from auth_client import AuthenticationRejected, AuthenticationUnavailable, LiteLLMAuthClient, _sanitize_key_info_payload


class FakeAsyncClient:
    response: httpx.Response | None = None
    error: Exception | None = None
    captured_headers: dict[str, str] = {}

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, url, headers):
        self.__class__.captured_headers = headers
        if self.__class__.error:
            raise self.__class__.error
        assert self.__class__.response is not None
        return self.__class__.response


@pytest.fixture(autouse=True)
def reset_fake(monkeypatch):
    FakeAsyncClient.response = None
    FakeAsyncClient.error = None
    FakeAsyncClient.captured_headers = {}
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)


def test_valid_key_returns_identity_without_logging_or_mutating_key():
    FakeAsyncClient.response = httpx.Response(
        200,
        json={"key": "hash-key", "info": {"status": "active", "models": ["smart-router"]}},
    )
    identity = asyncio.run(LiteLLMAuthClient("http://litellm", 1).validate_virtual_key("sk-secret"))
    assert identity.key_hash == "hash-key"
    assert FakeAsyncClient.captured_headers["Authorization"] == "Bearer sk-secret"


def test_invalid_key_is_rejected():
    FakeAsyncClient.response = httpx.Response(401, json={"error": {"message": "bad"}})
    with pytest.raises(AuthenticationRejected) as exc:
        asyncio.run(LiteLLMAuthClient("http://litellm", 1).validate_virtual_key("sk-secret"))
    assert exc.value.status_code == 401
    assert "sk-secret" not in repr(exc.value)


@pytest.mark.parametrize("status", ["revoked", "expired", "deleted"])
def test_non_active_status_is_rejected(status):
    FakeAsyncClient.response = httpx.Response(200, json={"key": "hash-key", "info": {"status": status}})
    with pytest.raises(AuthenticationRejected):
        asyncio.run(LiteLLMAuthClient("http://litellm", 1).validate_virtual_key("sk-secret"))


def test_blocked_key_is_rejected():
    FakeAsyncClient.response = httpx.Response(200, json={"key": "hash-key", "info": {"status": "active", "blocked": True}})
    with pytest.raises(AuthenticationRejected):
        asyncio.run(LiteLLMAuthClient("http://litellm", 1).validate_virtual_key("sk-secret"))


def test_auth_unavailable_fails_closed():
    FakeAsyncClient.error = httpx.ConnectError("down")
    with pytest.raises(AuthenticationUnavailable):
        asyncio.run(LiteLLMAuthClient("http://litellm", 1).validate_virtual_key("sk-secret"))


def test_key_info_response_logged_safely(caplog):
    FakeAsyncClient.response = httpx.Response(
        200,
        json={
            "key": "hash-key",
            "info": {
                "status": "active",
                "user_id": "user-secret",
                "models": ["smart-router"],
                "allowed_routes": ["/v1/chat/completions"],
            },
        },
    )
    caplog.set_level(logging.DEBUG, logger="context-cache-gateway.auth_client")

    asyncio.run(LiteLLMAuthClient("http://litellm", 1).validate_virtual_key("sk-secret"))

    assert "key_info_response status_code=200" in caplog.text
    assert "smart-router" in caplog.text
    assert "hash-key" not in caplog.text
    assert "user-secret" not in caplog.text
    assert "sk-secret" not in caplog.text


def test_key_info_sanitizer_omits_sensitive_values():
    sanitized = _sanitize_key_info_payload(
        {
            "key": "hash-key",
            "info": {
                "status": "active",
                "user_id": "user-secret",
                "team_id": "team-secret",
                "models": ["smart-router"],
                "permissions": {"secret": "value"},
            },
        }
    )

    assert sanitized["has_key"] is True
    assert sanitized["scope_fields_present"]["user_id"] is True
    assert sanitized["scope_fields_present"]["team_id"] is True
    assert sanitized["models"] == ["smart-router"]
    assert "hash-key" not in repr(sanitized)
    assert "user-secret" not in repr(sanitized)
    assert "team-secret" not in repr(sanitized)
    assert "value" not in repr(sanitized)
