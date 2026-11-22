# Prompt 01 — Exact-cache backend and unit tests

## Objective
Implement the storage/key foundation for exact caching without connecting cache reads/writes to the live gateway request path.

## First inspect
Inspect actual repository paths, gateway code, configuration conventions, dependencies, tests, and Compose files. Run the current test suite and record baseline results. Do not assume paths from notes.

## Requirements
1. Define a small backend interface: `get`, `set(key, value, ttl_seconds)`, `delete`, and `health_check`.
2. Implement a Redis/Valkey adapter using a maintained Python client; keep backend selection separate from gateway business logic.
3. Build deterministic canonicalization for every output-affecting field. Inspect and account for authenticated scope identity, model, messages/roles/content, temperature, top_p, max_tokens/max_completion_tokens, response_format, seed, stop, penalties, and all other supported generation controls.
4. If an unknown/unsupported field may affect output, mark the request non-cacheable rather than omitting it from the key.
5. Hash canonical bytes with a cryptographic digest; never put raw prompts in Redis keys.
6. Define a versioned cache-entry schema containing only fields needed to reconstruct a valid OpenAI-compatible response plus safe metadata. Never store auth headers, virtual keys, raw PII, vaults, token maps, restored responses, or request-scoped tokens.
7. Add bounded TTL configuration and maximum serialized entry size.
8. Add connection/operation timeouts. Backend errors must be safely representable as cache errors that the gateway can treat as misses.
9. Namespace keys and include schema/key versioning.
10. Add a guard that rejects admission if request/response serialization contains known privacy-placeholder patterns or configured sensitive markers. Never log matched values.

## Tests
- Canonicalization stable despite JSON key order.
- Different messages, model, generation settings, or scope produce different keys.
- Unknown fields force bypass.
- Key/schema version changes namespace.
- TTL bounds and max-size enforcement.
- Serialization round trip and corrupt/unknown schema treated as miss.
- Redis adapter behavior using fake/test backend.
- Timeout/error handling.
- Privacy detector rejects placeholders without logging values.

## Deliverables
Implementation, tests, safe config example, and `EXACT_CACHE_BACKEND_DESIGN.md` describing key inputs, exclusions, entry schema, TTL, and failure semantics.

## Do not
Integrate cache into live gateway flow yet; change the client API; edit classifier/router, routing config, `plugins/privacy_hook.py`, or `privacy/**`; add semantic/vector infrastructure; or log prompts, completions, keys, secrets, or PII.
