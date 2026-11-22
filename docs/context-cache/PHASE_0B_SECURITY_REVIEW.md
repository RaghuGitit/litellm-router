# Phase 0B Security Review

Date: 2026-11-09

## Authentication

The gateway does not duplicate LiteLLM virtual-key validation. It calls the supported `GET /key/info` endpoint with the client's own bearer token.

Controls:

- Accepts only HTTP 200 from `/key/info`.
- Requires `info.status == "active"`.
- Rejects blocked/non-active keys.
- Uses strict configurable timeouts.
- Fails closed when LiteLLM auth is unavailable.
- Does not cache authentication results.
- Preserves the original virtual key only in memory long enough to forward cache misses to LiteLLM.

Key logging:

- The gateway does not log virtual keys.
- Unit tests assert a synthetic key is not present in captured logs.

## Trusted Identity

Trusted identity is built only from LiteLLM-returned key info.

The gateway does not trust:

- request-body identity metadata,
- `metadata.user_id`,
- `metadata.user_api_key_*`,
- arbitrary client identity headers,
- caller-supplied tenant headers.

Scope fallback:

```text
ORGANIZATION -> PROJECT -> TEAM -> USER -> KEY
```

If higher-level identities are absent, key-hash scope is used.

## Authorization And Cache Eligibility

No cache is implemented in Phase 0B.

The future cache eligibility policy defaults conservative and denies eligibility when authorization cannot be proven locally:

- inactive key,
- missing model,
- model not directly listed,
- wildcard model grants,
- route not directly allowed,
- access groups,
- object permissions,
- non-empty arbitrary permissions,
- budget/rate-limit fields,
- streaming,
- tool calls.

Cache ineligibility does not reject the request. LiteLLM remains the final authorization and enforcement point for forwarded requests.

## Privacy

The gateway imports and reuses the existing `PrivacyService`; it does not copy or alter PII detection, token generation, vaults, masking, or restoration.

Controls:

- one `PrivacyService` instance per worker,
- unique request ID per request,
- request vault stays in process memory,
- response restoration uses only the originating request context,
- cleanup runs in `finally`,
- streaming follows the existing privacy policy and is rejected when policy rejects streaming,
- masking/restoration failures fail closed.

No request vaults are stored in cache or persistent storage.

## Forwarding

The gateway forwards sanitized JSON to LiteLLM with the original virtual key.

LiteLLM still performs:

- normal authentication,
- normal authorization,
- classifier execution,
- model routing,
- budget checks,
- provider invocation,
- existing logging/callback behavior.

The gateway does not modify `config.yaml`, classifier plugins, routing service files, privacy files, or client API shape.

## Response Handling

OpenAI-compatible JSON responses are returned as JSON with the upstream status code.

Upstream JSON errors are preserved with their status codes where possible.

Unexpected non-JSON upstream responses return a gateway `502` with `upstream_invalid_response`.

Provider/network unavailability returns `503` and does not bypass authentication or privacy.

## Known Residual Risks

- Cache-hit authorization parity is intentionally not solved in Phase 0B. Future cache implementation must keep the conservative eligibility policy or add a supported effective-authorization check.
- Cached sanitized responses containing restorable PII tokens remain unsafe across request vaults. Phase 0B implements no cache and does not alter token generation.
- Multi-worker deployments must keep request masking and restoration in the same worker for the same request. This is true for the current forwarding-only flow.
- Gateway access logs from Uvicorn include paths and statuses but not bearer tokens. Avoid enabling debug logging that prints request headers.

## Security Decision

Phase 0B satisfies the security constraints for a forwarding-only gateway skeleton. It is safe to proceed to a later cache phase only if cache hits are limited to cases where authorization and privacy restoration safety are explicitly proven.
