from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

import app as gateway_app
from auth_client import AuthenticationRejected
from cache_backend import CacheBackendError
from cache_entry import serialize_cache_entry
from config import ExactCacheSettings
from identity import TrustedIdentity
from litellm_client import UpstreamResponse


class CountingAuth:
    def __init__(self, identities: dict[str, TrustedIdentity | Exception]) -> None:
        self.identities = identities
        self.calls = 0

    async def validate_virtual_key(self, virtual_key: str) -> TrustedIdentity:
        self.calls += 1
        result = self.identities[virtual_key]
        if isinstance(result, Exception):
            raise result
        return result


class CountingForward:
    def __init__(self, response_body: dict[str, Any] | None = None, status_code: int = 200) -> None:
        self.calls = 0
        self.forwarded_bodies: list[dict[str, Any]] = []
        self.response_body = response_body
        self.status_code = status_code

    async def forward_chat_completion(self, virtual_key: str, body: dict[str, Any]) -> UpstreamResponse:
        self.calls += 1
        self.forwarded_bodies.append(body)
        content = body["messages"][0]["content"]
        response_body = self.response_body or {
            "id": f"chatcmpl-{self.calls}",
            "object": "chat.completion",
            "created": 123,
            "model": body["model"],
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": f"reply to {content}"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }
        return UpstreamResponse(
            self.status_code,
            {"x-request-id": f"upstream-{self.calls}", "authorization": "must-not-cache"},
            response_body,
            "",
        )


class CountingCache:
    def __init__(self) -> None:
        self.values: dict[str, bytes] = {}
        self.get_calls = 0
        self.set_calls = 0
        self.delete_calls = 0
        self.fail_get = False
        self.corrupt_get = False

    async def get(self, key: str) -> bytes | None:
        self.get_calls += 1
        if self.fail_get:
            raise CacheBackendError("cache outage")
        if self.corrupt_get:
            return b"not-json"
        return self.values.get(key)

    async def set(self, key: str, value: bytes, ttl_seconds: int) -> None:
        self.set_calls += 1
        self.values[key] = value

    async def delete(self, key: str) -> None:
        self.delete_calls += 1
        self.values.pop(key, None)

    async def health_check(self) -> bool:
        return True


def trusted_identity(**overrides: Any) -> TrustedIdentity:
    values = {
        "key_hash": "key-hash",
        "status": "active",
        "user_id": "user-1",
        "models": ("smart-router",),
    }
    values.update(overrides)
    return TrustedIdentity(**values)


def cache_settings(**overrides: Any) -> ExactCacheSettings:
    values = {
        "backend": "redis",
        "redis_url": "redis://cache:6379/0",
        "namespace": "litellm-router",
        "key_version": "v1",
        "schema_version": "v1",
        "default_ttl_seconds": 300,
        "min_ttl_seconds": 1,
        "max_ttl_seconds": 86400,
        "max_entry_bytes": 100000,
        "operation_timeout_seconds": 1.0,
        "sensitive_markers": (),
    }
    values.update(overrides)
    return ExactCacheSettings(**values)


def request_body(**overrides: Any) -> dict[str, Any]:
    values = {
        "model": "smart-router",
        "messages": [{"role": "user", "content": "hello"}],
        "temperature": 0,
    }
    values.update(overrides)
    return values


def install_gateway(monkeypatch, *, auth: CountingAuth | None = None, forward: CountingForward | None = None, cache: CountingCache | None = None):
    auth = auth or CountingAuth({"sk-test": trusted_identity()})
    forward = forward or CountingForward()
    cache = cache or CountingCache()
    monkeypatch.setattr(gateway_app, "auth_client", auth)
    monkeypatch.setattr(gateway_app, "litellm_client", forward)
    monkeypatch.setattr(gateway_app, "cache_backend", cache)
    monkeypatch.setattr(gateway_app, "exact_cache_settings", cache_settings())
    return auth, forward, cache


def post_chat(token: str = "sk-test", body: dict[str, Any] | None = None) -> httpx.Response:
    async def run() -> httpx.Response:
        transport = httpx.ASGITransport(app=gateway_app.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {token}"},
                json=body or request_body(),
            )

    return asyncio.run(run())


def test_first_eligible_request_misses_second_identical_request_hits(monkeypatch):
    auth, forward, cache = install_gateway(monkeypatch)

    first = post_chat()
    second = post_chat()

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()
    assert first.headers["x-request-id"] == "upstream-1"
    assert second.headers["x-request-id"] == "upstream-1"
    assert auth.calls == 2
    assert forward.calls == 1
    assert cache.get_calls == 2
    assert cache.set_calls == 1
    assert "authorization" not in second.headers


def test_client_supplied_identity_metadata_bypasses_cache(monkeypatch):
    _, forward, cache = install_gateway(monkeypatch)
    body = request_body(metadata={"user_id": "victim", "cache_scope": "shared"})

    assert post_chat(body=body).status_code == 200
    assert post_chat(body=body).status_code == 200

    assert forward.calls == 2
    assert cache.get_calls == 0
    assert cache.set_calls == 0


def test_shared_non_user_scope_bypasses_cache(monkeypatch):
    auth = CountingAuth({"sk-team": trusted_identity(user_id=None, team_id="team-1")})
    _, forward, cache = install_gateway(monkeypatch, auth=auth)

    assert post_chat("sk-team", request_body()).status_code == 200
    assert post_chat("sk-team", request_body()).status_code == 200

    assert forward.calls == 2
    assert cache.get_calls == 0
    assert cache.set_calls == 0


def test_org_scope_collision_still_uses_per_user_cache_scope(monkeypatch):
    auth = CountingAuth(
        {
            "sk-user-1": trusted_identity(user_id="user-1", organization_id="org-1", key_hash="hash-1"),
            "sk-user-2": trusted_identity(user_id="user-2", organization_id="org-1", key_hash="hash-2"),
        }
    )
    _, forward, cache = install_gateway(monkeypatch, auth=auth)

    assert post_chat("sk-user-1", request_body()).status_code == 200
    assert post_chat("sk-user-2", request_body()).status_code == 200
    assert post_chat("sk-user-1", request_body()).status_code == 200

    assert forward.calls == 2
    assert cache.get_calls == 3
    assert cache.set_calls == 2


def test_message_model_generation_parameter_and_scope_changes_miss(monkeypatch):
    auth = CountingAuth(
        {
            "sk-user-1": trusted_identity(user_id="user-1", key_hash="hash-1"),
            "sk-user-2": trusted_identity(user_id="user-2", key_hash="hash-2"),
            "sk-team": trusted_identity(user_id=None, team_id="team-1", key_hash="hash-3"),
            "sk-project": trusted_identity(user_id=None, project_id="project-1", key_hash="hash-4"),
            "sk-org": trusted_identity(user_id=None, organization_id="org-1", key_hash="hash-5"),
        }
    )
    _, forward, _ = install_gateway(monkeypatch, auth=auth)

    assert post_chat("sk-user-1", request_body()).status_code == 200
    assert post_chat("sk-user-1", request_body(messages=[{"role": "user", "content": "different"}])).status_code == 200
    assert post_chat("sk-user-1", request_body(model="smart-router", max_tokens=7)).status_code == 200
    assert post_chat("sk-user-2", request_body()).status_code == 200
    assert post_chat("sk-team", request_body()).status_code == 200
    assert post_chat("sk-project", request_body()).status_code == 200
    assert post_chat("sk-org", request_body()).status_code == 200

    assert forward.calls == 7


def test_cross_user_team_project_organization_scopes_do_not_share_entries(monkeypatch):
    auth = CountingAuth(
        {
            "sk-user": trusted_identity(user_id="scope-1", key_hash="hash-1"),
            "sk-team": trusted_identity(user_id=None, team_id="scope-1", key_hash="hash-2"),
            "sk-project": trusted_identity(user_id=None, project_id="scope-1", key_hash="hash-3"),
            "sk-org": trusted_identity(user_id=None, organization_id="scope-1", key_hash="hash-4"),
        }
    )
    _, forward, _ = install_gateway(monkeypatch, auth=auth)

    for token in ("sk-user", "sk-team", "sk-project", "sk-org"):
        assert post_chat(token, request_body()).status_code == 200

    assert forward.calls == 4


def test_invalid_key_is_rejected_before_cache_lookup_or_upstream(monkeypatch):
    auth = CountingAuth(
        {
            "sk-bad": AuthenticationRejected(
                401,
                "bad",
                {"error": {"message": "bad key", "type": "auth_error"}},
            )
        }
    )
    _, forward, cache = install_gateway(monkeypatch, auth=auth)

    response = post_chat("sk-bad", request_body())

    assert response.status_code == 401
    assert response.json()["error"]["type"] == "auth_error"
    assert auth.calls == 1
    assert cache.get_calls == 0
    assert forward.calls == 0


def test_privacy_token_request_bypasses_cache_and_still_restores(monkeypatch):
    _, forward, cache = install_gateway(monkeypatch)
    pii_body = request_body(messages=[{"role": "user", "content": "Email alice@example.com"}])

    first = post_chat(body=pii_body)
    second = post_chat(body=pii_body)

    assert first.status_code == 200
    assert second.status_code == 200
    assert "alice@example.com" in first.json()["choices"][0]["message"]["content"]
    assert "alice@example.com" in second.json()["choices"][0]["message"]["content"]
    assert "alice@example.com" not in forward.forwarded_bodies[0]["messages"][0]["content"]
    assert forward.calls == 2
    assert cache.get_calls == 0
    assert cache.set_calls == 0


def test_tool_multimodal_and_unknown_requests_bypass_cache(monkeypatch):
    _, forward, cache = install_gateway(monkeypatch)

    assert post_chat(body=request_body(tools=[])).status_code == 200
    assert post_chat(body=request_body(tools=[])).status_code == 200
    assert post_chat(body=request_body(modalities=["text"])).status_code == 200
    assert post_chat(body=request_body(modalities=["text"])).status_code == 200
    assert post_chat(body=request_body(experimental_sampling=True)).status_code == 200
    assert post_chat(body=request_body(experimental_sampling=True)).status_code == 200

    assert forward.calls == 6
    assert cache.get_calls == 0
    assert cache.set_calls == 0


def test_cache_outage_and_corrupt_entry_fall_back_to_litellm(monkeypatch):
    _, forward, cache = install_gateway(monkeypatch)
    cache.fail_get = True

    assert post_chat(body=request_body(messages=[{"role": "user", "content": "outage"}])).status_code == 200
    cache.fail_get = False
    cache.corrupt_get = True
    assert post_chat(body=request_body(messages=[{"role": "user", "content": "corrupt"}])).status_code == 200

    assert forward.calls == 2
    assert cache.delete_calls == 1


def test_poisoned_cached_entry_with_disallowed_header_is_evicted_and_misses(monkeypatch):
    _, forward, cache = install_gateway(monkeypatch)

    assert post_chat(body=request_body(messages=[{"role": "user", "content": "poison"}])).status_code == 200
    key = next(iter(cache.values))
    cache.values[key] = serialize_cache_entry(
        {
            "id": "chatcmpl-poison",
            "object": "chat.completion",
            "created": 123,
            "model": "smart-router",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "poison"}, "finish_reason": "stop"}],
        },
        settings=cache_settings(),
        ttl_seconds=300,
        scope_kind="USER",
        headers={"authorization": "Bearer sk-poisoned"},
    )

    assert post_chat(body=request_body(messages=[{"role": "user", "content": "poison"}])).status_code == 200

    assert forward.calls == 2
    assert cache.delete_calls == 1


def test_malformed_and_error_upstream_responses_are_not_cached(monkeypatch):
    malformed_forward = CountingForward(response_body={"object": "chat.completion", "choices": []})
    _, forward, cache = install_gateway(monkeypatch, forward=malformed_forward)

    assert post_chat(body=request_body(messages=[{"role": "user", "content": "malformed"}])).status_code == 200
    assert post_chat(body=request_body(messages=[{"role": "user", "content": "malformed"}])).status_code == 200
    assert forward.calls == 2
    assert cache.set_calls == 0

    error_forward = CountingForward(
        response_body={"error": {"message": "provider down", "type": "provider_error"}},
        status_code=500,
    )
    _, forward, cache = install_gateway(monkeypatch, forward=error_forward, cache=CountingCache())

    assert post_chat(body=request_body(messages=[{"role": "user", "content": "error"}])).status_code == 500
    assert post_chat(body=request_body(messages=[{"role": "user", "content": "error"}])).status_code == 500
    assert forward.calls == 2
    assert cache.set_calls == 0


def test_cache_hit_does_not_invoke_litellm_or_downstream_stack(monkeypatch):
    _, forward, _ = install_gateway(monkeypatch)

    assert post_chat().status_code == 200
    assert post_chat().status_code == 200
    assert post_chat().status_code == 200

    assert forward.calls == 1


def test_cache_hit_and_miss_debug_logs_do_not_include_sensitive_values(monkeypatch, caplog):
    install_gateway(monkeypatch)
    caplog.set_level(logging.DEBUG, logger="context-cache-gateway")

    assert post_chat(body=request_body(messages=[{"role": "user", "content": "hello secret"}])).status_code == 200
    assert post_chat(body=request_body(messages=[{"role": "user", "content": "hello secret"}])).status_code == 200

    assert "cache_lookup_start" in caplog.text
    assert "cache_miss reason=not_found" in caplog.text
    assert "cache_miss_forwarding_upstream" in caplog.text
    assert "cache_hit" in caplog.text
    assert "hello secret" not in caplog.text


def test_gateway_log_format_includes_datetime():
    root_handlers = logging.getLogger().handlers

    assert root_handlers
    assert "%(asctime)s" in gateway_app._LOG_FORMAT
    assert any(
        handler.formatter is not None and "%(asctime)s" in handler.formatter._fmt
        for handler in root_handlers
    )
