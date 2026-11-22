# Phase 0B Implementation

Date: 2026-11-09

## Summary

Implemented an independent FastAPI Context Cache Gateway under `context-cache-gateway/`.

This phase includes:

- LiteLLM virtual-key self-validation via `GET /key/info`.
- Immutable trusted identity derived only from LiteLLM key info.
- Conservative future cache eligibility policy.
- Direct reuse of existing `privacy.service.PrivacyService`.
- Non-streaming `POST /v1/chat/completions` forwarding to LiteLLM.
- Response restoration within the originating request vault.
- Compose overlay service in `docker-compose.context-cache.yml`.

This phase does not include Redis, Qdrant, exact cache lookup, semantic cache lookup, cache admission, or cache writes.

## New Gateway Files

- `context-cache-gateway/app.py`
- `context-cache-gateway/config.py`
- `context-cache-gateway/auth_client.py`
- `context-cache-gateway/identity.py`
- `context-cache-gateway/authorization.py`
- `context-cache-gateway/privacy_adapter.py`
- `context-cache-gateway/litellm_client.py`
- `context-cache-gateway/requirements.txt`
- `context-cache-gateway/Dockerfile`
- `docker-compose.context-cache.yml`

## Tests Added

- `tests/context_cache_gateway/__init__.py`
- `tests/context_cache_gateway/conftest.py`
- `tests/context_cache_gateway/test_app.py`
- `tests/context_cache_gateway/test_auth_client.py`
- `tests/context_cache_gateway/test_identity_authorization.py`
- `tests/context_cache_gateway/test_privacy_adapter.py`

## Authentication Flow

The gateway accepts the existing client `Authorization: Bearer <virtual-key>` header.

It validates the key by calling LiteLLM:

```http
GET /key/info
Authorization: Bearer <same-client-virtual-key>
```

It accepts only:

- HTTP 200
- `info.status == "active"`
- not blocked

It does not use the LiteLLM master key for self-validation. It does not cache auth results in this phase.

## Identity Flow

`identity.py` builds an immutable `TrustedIdentity` from the LiteLLM response. It does not invent missing values.

Scope selection:

```text
ORGANIZATION -> PROJECT -> TEAM -> USER -> KEY
```

If organization/project/team/user identity is absent, the authenticated key hash is the scope.

## Cache Eligibility Policy

No cache exists in Phase 0B, but `authorization.py` implements a future-facing conservative eligibility decision:

- returns `eligible`
- returns a `reason_code`
- includes the trusted identity

It denies eligibility for inactive keys, unproven model/route authorization, streaming, tool calls, wildcards, access groups, object permissions, arbitrary permissions, and budget/rate-limit cases.

Requests are not rejected merely because they are cache-ineligible. They are forwarded normally to LiteLLM.

## Privacy Flow

`privacy_adapter.py` imports and reuses `PrivacyService`.

Per request:

1. Create a unique in-process request ID.
2. Start a `RequestVault`.
3. Mask request messages using the existing privacy service.
4. Forward sanitized messages to LiteLLM.
5. Restore the LiteLLM response using the same request context.
6. Cleanup in `finally`.

Streaming is rejected when the privacy policy rejects streaming.

## Forwarding Flow

`litellm_client.py` forwards non-streaming chat completions to:

```text
{LITELLM_INTERNAL_URL}/v1/chat/completions
```

It preserves the original virtual key in the Authorization header and forwards the sanitized JSON body. LiteLLM remains responsible for final authentication, authorization, classifier execution, routing, budgets, logging, and provider invocation.

## Compose Overlay

`docker-compose.context-cache.yml` adds `context-cache-gateway` without modifying `docker-compose.quickstart.yml`.

Environment variables:

- `LITELLM_INTERNAL_URL`
- `PRIVACY_POLICY_PATH`
- `GATEWAY_HOST`
- `GATEWAY_PORT`
- `GATEWAY_HTTP_TIMEOUT_SECONDS`
- `LOG_LEVEL`

Default exposed bind:

```text
127.0.0.1:4100 -> 4100
```

## Unsupported In Phase 0B

- Streaming responses.
- Tool-call caching.
- Any cache lookup/write.
- Redis or Qdrant.
- Cross-request response restoration for PII-bearing cached responses.
- Replaying complex LiteLLM authorization on cache hits.

## Protected Files

No protected files were intentionally modified:

- `plugins/remote_classifier.py`
- `routing-service/**`
- `config.yaml`
- `plugins/privacy_hook.py`
- `privacy/**`
- existing client request/response contract
