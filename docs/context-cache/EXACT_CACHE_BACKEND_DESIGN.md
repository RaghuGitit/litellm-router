# Exact Cache Backend Design

Phase 01 adds the exact-cache storage and key foundation only. Cache reads and writes are intentionally not connected to the live gateway request path.

## Backend

The cache backend contract is intentionally small:

- `get(key) -> bytes | None`
- `set(key, value, ttl_seconds) -> None`
- `delete(key) -> None`
- `health_check() -> bool`

`RedisCacheBackend` uses `redis.asyncio` from the maintained `redis` Python package and applies connection and operation timeouts. Backend failures are raised as `CacheBackendError`, which is safe for a future gateway caller to treat as a cache miss.

## Key Inputs

Exact-cache keys include:

- Authenticated scope kind and value from `TrustedIdentity`.
- Cache key version and entry schema version.
- Model and chat messages, including role, content, and optional name.
- Supported generation controls such as temperature, top_p, max token controls, response_format, seed, stop, penalties, logit_bias, logprobs, top_logprobs, n, prediction, service_tier, reasoning_effort, verbosity, user, and metadata.

The canonical form is stable JSON with sorted object keys and compact separators. Lists preserve order. The Redis key stores only:

`{namespace}:exact:{schema_version}:{key_version}:{sha256_digest}`

Raw prompts, completions, virtual keys, headers, and PII are never embedded in Redis keys.

## Bypass Conditions

Requests are marked non-cacheable when an unknown field may affect output, when required `model` or `messages` are missing, or when tool/function/multimodal/streaming fields appear. Unsupported message roles and unknown message fields also bypass caching.

## Entry Schema

Serialized entries are versioned JSON bytes:

- `schema_version`
- `status_code`: successful upstream response status.
- `headers`: a small allowlist of safe response headers.
- `response`: the OpenAI-compatible JSON response body needed to reconstruct the response.
- `metadata`: safe operational metadata only: creation time, TTL, scope kind, and key version.

Entries must not contain auth headers, virtual keys, raw PII, vault contents, privacy token maps, restored response internals, or request-scoped tokens.

## TTL And Size

`ExactCacheSettings` defines default, minimum, and maximum TTLs plus `CACHE_MAX_ENTRY_BYTES`. Serialization rejects entries outside TTL bounds or larger than the configured maximum.

## Privacy Guard

Admission scanning rejects request/response pairs containing known privacy placeholder patterns such as `[[PII_*_...]]` or configured sensitive markers. The guard returns reason codes only and does not log matched values.

## Failure Semantics

Corrupt entries and entries with unknown schema versions deserialize as misses. Redis timeouts and client errors become `CacheBackendError`; a future gateway integration can catch that error, skip the cache, and continue with the upstream LiteLLM request.
