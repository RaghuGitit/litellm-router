# Cache Admission Security Review

Date: 2026-11-29

## Threat Model

The exact cache can incorrectly reuse a response if admission trusts client-supplied identity, shares entries across scopes, stores request-scoped privacy tokens, accepts malformed upstream data, or replays poisoned cache entries. The gateway assumes Redis/Valkey is an internal component, but still treats invalid or unexpected cache contents as untrusted data.

Primary risks reviewed:

- Cross-user or cross-tenant response reuse.
- Client-forged cache scope, cache key, or identity metadata.
- Reuse of masked privacy placeholders without the original request vault.
- Cache poisoning through malformed entries, unsafe headers, or invalid response envelopes.
- Authorization, budget, route, classifier, or provider accounting bypass.
- Storage of raw/restored PII, bearer keys, vault contents, token maps, request-scoped placeholders, credentials, or configured sensitive markers.

## Trusted Inputs

Authenticated identity is derived only from LiteLLM `GET /key/info` via `identity_from_key_info`. Client request bodies, headers, and metadata are not accepted as cache scope. If request metadata contains scope-like fields such as `user_id`, `team_id`, `tenant_id`, `cache_scope`, `cache_key`, or `cache_entry`, exact cache is bypassed.

Every request validates the current bearer key before cache lookup. Cache lookup happens only after current-request privacy masking, so cache keys are built from the masked request and trusted cache scope.

## Scope Policy

The Phase 03 policy is per-user isolation only. The cache scope used for keys is `USER:{trusted_user_id}` from LiteLLM metadata. If a stable trusted user scope is not available, cache is bypassed.

Organization, project, team, and key-only scopes are not shared cache scopes in this phase. Even when LiteLLM returns organization or project fields, the cache key uses the trusted user id when present. This avoids cross-user reuse inside a shared org/project/team until a shared-scope policy is explicitly documented and verified.

## Allow Rules

The gateway may look up and store an exact-cache entry only when all of these are true:

- LiteLLM `/key/info` accepts the virtual key for the current request.
- Authorization parity is conservatively proven by direct model grants or the LiteLLM `all-proxy-models` grant, direct route eligibility, and no ambiguous permission, object permission, access group, budget, or rate-limit state.
- A trusted user id is available from LiteLLM metadata.
- The request is non-streaming, text/chat-only, without tools/functions/multimodal controls.
- All output-affecting fields are known and included in the canonical key.
- `response_format`, when present, is one of `text`, `json_object`, or `json_schema`.
- Current-request privacy masking produced no request-scoped placeholders in the cache-admitted request.
- Request and response scans find no privacy placeholders, credential patterns, configured sensitive markers, vault data, token maps, or secrets.
- Upstream response is a successful `200` complete chat completion envelope with `id`, `object`, `created`, `model`, non-empty `choices`, assistant messages, and finish reasons.

## Deny Rules

The gateway bypasses exact cache for:

- Missing trusted user scope.
- Client-supplied identity/cache-scope metadata.
- Unknown output-affecting request fields.
- Streaming, tools, functions, multimodal, unsupported response formats, unsupported message roles, or tool/function message fields.
- Privacy placeholders or configured sensitive markers.
- Credential/secret markers such as bearer authorization strings, API key assignments, password assignments, secret assignments, or `sk-...` tokens.
- Ambiguous LiteLLM authorization state: object permissions, access groups, permission maps, budgets, rate limits, wildcard model grants other than `all-proxy-models`, or unproven route/model grants.
- Upstream errors, non-JSON responses, partial or malformed chat completion envelopes, and non-200 statuses.
- Cache entries with unknown schema versions, invalid JSON, unexpected top-level fields, unexpected metadata fields, invalid headers, unsafe headers, unsafe body content, or malformed response envelopes.

Corrupt, schema-invalid, unsafe, or structurally unexpected cache entries are treated as misses and evicted when practical.

## Stored Data Evidence

Cache keys contain only namespace, schema version, key version, and a SHA-256 digest of canonical bytes. Raw prompts, response text, and keys are never embedded in Redis keys.

Cache entries contain:

- Successful response status code.
- A small allowlist of response headers: `x-request-id`, `openai-organization`, `openai-processing-ms`, and `openai-version`.
- The OpenAI-compatible upstream JSON response body.
- Safe metadata: creation time, TTL, scope kind, and key version.

Cache entries do not include auth headers, virtual keys, raw/restored request bodies, raw/restored PII outside the upstream response envelope, privacy vaults, token maps, request-scoped restoration state, or client-provided cache keys/entries. Admission scans reject request-scoped privacy placeholders and configured sensitive markers before storage. Safe-hit validation repeats response/header checks before replay.

## Residual Risks

`/key/info` does not reproduce every LiteLLM side effect. The gateway still forwards cache misses to LiteLLM, and LiteLLM remains authoritative for classifier, router, provider, budget, rate-limit, and policy enforcement. Cache hits intentionally avoid invoking that downstream path, so the admission gate bypasses caching whenever budget, rate-limit, permission, object permission, route, model, or access-group parity is uncertain.

The `all-proxy-models` grant is treated as a direct LiteLLM model grant based on observed `/key/info` behavior. If LiteLLM changes the meaning of that sentinel, the cache policy should be revisited.

The credential detector is conservative pattern matching, not a full secret scanner. Operators should continue avoiding secrets in prompts/responses and configure `CACHE_SENSITIVE_MARKERS` for deployment-specific sensitive markers.

## Test Evidence

Baseline before Phase 03 changes:

```text
51 passed, 1 warning in 7.19s
```

After Phase 03 hardening:

```text
60 passed, 1 warning in 5.80s
```

Added coverage includes client-supplied scope metadata bypass, per-user scope isolation when org IDs collide, no caching for non-user shared scopes, malformed/error upstream response denial, poisoned cache entry eviction, unexpected cache schema field denial, unsupported response format denial, and credential marker detection.
