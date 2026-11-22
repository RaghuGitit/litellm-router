from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx
import pytest

import app as gateway_app
from auth_client import AuthenticationRejected
from identity import TrustedIdentity
from litellm_client import UpstreamResponse


class FakeAuth:
    def __init__(self, result: TrustedIdentity | Exception):
        self.result = result

    async def validate_virtual_key(self, virtual_key: str) -> TrustedIdentity:
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeForward:
    def __init__(self, response: UpstreamResponse):
        self.response = response
        self.forwarded_key: str | None = None
        self.forwarded_body: dict[str, Any] | None = None

    async def forward_chat_completion(self, virtual_key: str, body: dict[str, Any]) -> UpstreamResponse:
        self.forwarded_key = virtual_key
        self.forwarded_body = body
        return self.response


class FailingPrivacy:
    def mask_chat_completion(self, body):
        raise RuntimeError("privacy failed")


def test_successful_chat_completion_masks_forwards_and_restores(monkeypatch):
    identity = TrustedIdentity(key_hash="hash-key", status="active", models=("smart-router",))
    forward = FakeForward(UpstreamResponse(200, {}, None, ""))

    async def forward_with_token(virtual_key: str, body: dict[str, Any]) -> UpstreamResponse:
        forward.forwarded_key = virtual_key
        forward.forwarded_body = body
        masked_text = body["messages"][0]["content"]
        return UpstreamResponse(200, {}, {"choices": [{"message": {"content": f"Reply to {masked_text}"}}]}, "")

    forward.forward_chat_completion = forward_with_token
    monkeypatch.setattr(gateway_app, "auth_client", FakeAuth(identity))
    monkeypatch.setattr(gateway_app, "litellm_client", forward)

    async def run():
        transport = httpx.ASGITransport(app=gateway_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer sk-secret"},
                json={"model": "smart-router", "messages": [{"role": "user", "content": "Email alice@example.com"}]},
            )

    response = asyncio.run(run())

    assert response.status_code == 200
    assert "alice@example.com" in response.json()["choices"][0]["message"]["content"]
    assert forward.forwarded_key == "sk-secret"
    assert "alice@example.com" not in forward.forwarded_body["messages"][0]["content"]


def test_authentication_error_preserves_error_shape(monkeypatch):
    monkeypatch.setattr(
        gateway_app,
        "auth_client",
        FakeAuth(AuthenticationRejected(401, "bad", {"error": {"message": "bad key", "type": "auth_error"}})),
    )
    async def run():
        transport = httpx.ASGITransport(app=gateway_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer sk-secret"},
                json={"model": "smart-router", "messages": [{"role": "user", "content": "hi"}]},
            )

    response = asyncio.run(run())
    assert response.status_code == 401
    assert response.json()["error"]["type"] == "auth_error"


def test_provider_error_is_forwarded(monkeypatch):
    identity = TrustedIdentity(key_hash="hash-key", status="active", models=("smart-router",))
    monkeypatch.setattr(gateway_app, "auth_client", FakeAuth(identity))
    monkeypatch.setattr(
        gateway_app,
        "litellm_client",
        FakeForward(UpstreamResponse(500, {}, {"error": {"message": "provider down", "type": "provider_error"}}, "")),
    )
    async def run():
        transport = httpx.ASGITransport(app=gateway_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer sk-secret"},
                json={"model": "smart-router", "messages": [{"role": "user", "content": "hi"}]},
            )

    response = asyncio.run(run())
    assert response.status_code == 500
    assert response.json()["error"]["type"] == "provider_error"


def test_invalid_request_and_unexpected_upstream(monkeypatch):
    identity = TrustedIdentity(key_hash="hash-key", status="active", models=("smart-router",))
    monkeypatch.setattr(gateway_app, "auth_client", FakeAuth(identity))
    async def invalid_run():
        transport = httpx.ASGITransport(app=gateway_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer sk-secret"},
                json={"model": "smart-router"},
            )

    invalid = asyncio.run(invalid_run())
    assert invalid.status_code == 400

    monkeypatch.setattr(
        gateway_app,
        "litellm_client",
        FakeForward(UpstreamResponse(200, {}, None, "<html>nope</html>")),
    )
    async def upstream_run():
        transport = httpx.ASGITransport(app=gateway_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer sk-secret"},
                json={"model": "smart-router", "messages": [{"role": "user", "content": "hi"}]},
            )

    upstream = asyncio.run(upstream_run())
    assert upstream.status_code == 502
    assert upstream.json()["error"]["type"] == "upstream_invalid_response"


def test_privacy_error_fails_closed(monkeypatch):
    identity = TrustedIdentity(key_hash="hash-key", status="active", models=("smart-router",))
    monkeypatch.setattr(gateway_app, "auth_client", FakeAuth(identity))
    monkeypatch.setattr(gateway_app, "privacy_adapter", FailingPrivacy())

    async def run():
        transport = httpx.ASGITransport(app=gateway_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer sk-secret"},
                json={"model": "smart-router", "messages": [{"role": "user", "content": "hi"}]},
            )

    response = asyncio.run(run())
    assert response.status_code == 500
    assert response.json()["error"]["type"] == "gateway_error"


def test_virtual_key_not_logged(monkeypatch, caplog):
    identity = TrustedIdentity(key_hash="hash-key", status="active", models=("smart-router",))
    monkeypatch.setattr(gateway_app, "auth_client", FakeAuth(identity))
    monkeypatch.setattr(
        gateway_app,
        "litellm_client",
        FakeForward(UpstreamResponse(200, {}, {"choices": [{"message": {"content": "ok"}}]}, "")),
    )
    caplog.set_level(logging.DEBUG)
    async def run():
        transport = httpx.ASGITransport(app=gateway_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            await client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer sk-very-secret"},
                json={"model": "smart-router", "messages": [{"role": "user", "content": "hi"}]},
            )

    asyncio.run(run())
    assert "sk-very-secret" not in caplog.text
