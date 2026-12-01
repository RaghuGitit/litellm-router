# Prompt 03 — Harden cache admission, privacy, and scope isolation

## Objective
Review exact-cache integration for cross-scope leakage, unsafe reuse, cache poisoning, and authorization bypass.

## Tasks
1. Trace every trusted identity field to LiteLLM `/key/info`; reject client-supplied identity metadata.
2. Make scope identity conservative. If stable trusted scope cannot be established, bypass caching.
3. Default to per-user isolation unless a shared-scope policy is explicitly documented and verified.
4. Ensure lookup occurs only after per-request key validation and current-request privacy processing.
5. Deny caching for streaming, tools/functions, multimodal requests, unsupported formats, unknown fields, privacy placeholders/tokens, credentials/secrets/sensitive markers, uncertain authorization, or budget/rate-limit conditions whose expected enforcement/accounting would be bypassed.
6. Cache only successful, complete, non-streaming, structurally valid responses. Reject errors, partial/malformed envelopes, request-scoped tokens, and sensitive markers.
7. Only cache responses returned by the authenticated LiteLLM upstream for the current request. Never accept client-provided cache keys/entries.
8. Treat unknown schema, invalid serialization, unexpected fields, and corrupt entries as misses; evict safely where practical.
9. Avoid mutating shared cached objects in the response path.
10. Add adversarial tests for client-supplied identity, scope collision, token detection, malformed/error responses, and cross-user isolation.
11. Document residual risks. Do not claim `/key/info` alone reproduces every LiteLLM authorization or budget side effect.

## Deliverables
Security changes/tests and `CACHE_ADMISSION_SECURITY_REVIEW.md` with threat model, allow/deny rules, scope policy, residual risks, and evidence that raw/restored PII, keys, vaults, token maps, and request-scoped placeholders are never stored.

Do not change privacy implementation, classifier/router, routing config, or client API. When uncertain, bypass.
