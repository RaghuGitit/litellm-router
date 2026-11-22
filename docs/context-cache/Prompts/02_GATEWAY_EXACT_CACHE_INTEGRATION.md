# Prompt 02 — Integrate exact cache into the gateway

## Objective
Connect the exact-cache abstraction to the existing FastAPI gateway. Eligible identical requests should return from the gateway without invoking LiteLLM. Preserve the already validated PII masking/restoration behavior.

## First
Inspect the actual gateway, cache abstraction, auth client, identity resolver, authorization checks, privacy adapter, and tests. Run the full baseline. Do not assume paths or function names.

## Required flow
1. Receive the existing OpenAI-compatible request.
2. Validate the virtual key on every request through LiteLLM `GET /key/info` using the same bearer key. Do not cache auth.
3. Derive trusted identity/scope only from LiteLLM metadata. Ignore client-supplied identity, tenant, user, or cache-scope headers/metadata.
4. Apply conservative authorization/cache eligibility. If parity is uncertain, bypass cache.
5. Start a fresh request-scoped privacy vault and mask messages using the existing privacy service.
6. If masked content contains request-scoped placeholders/tokens, bypass cache.
7. For eligible requests, compute a canonical key from masked request, trusted scope, and all output-affecting parameters.
8. Look up Redis/Valkey.
9. On safe hit, return a valid OpenAI-compatible response directly without LiteLLM. It must not require restoration using a previous request's vault.
10. On miss/error, forward masked request and original virtual key to LiteLLM. LiteLLM remains authoritative for its existing auth, authorization, classifier, routing, provider, budget, and rate-limit behavior.
11. Cache only safe, complete, eligible upstream responses with bounded TTL and size.
12. Return upstream response using the existing current-request privacy restoration path.
13. Always clean up the current vault in `finally`, including exceptions/cancellation.

If the proven privacy lifecycle requires a different order, preserve it and document why. Never weaken privacy to fit caching.

## Cache-hit restrictions
- Every request authenticates before lookup.
- Bypass when model/route grants, access groups, object permissions, budgets, rate limits, or other authorization conditions cannot be proven equivalent.
- Never cache streaming, tool/function, multimodal, unsupported response modes, or unknown output-affecting request fields.
- Never cache requests/responses containing PII placeholders, privacy tokens, credentials, secrets, or sensitive markers.
- Do not use an earlier request's vault for restoration.
- Preserve response envelope, status, and relevant headers.

## Required tests
Use a mocked LiteLLM upstream with call counters:
- First eligible request misses and calls upstream once.
- Second identical request in same trusted scope hits; upstream count remains one.
- Message/model/generation parameter/scope change causes miss.
- Cross-user/team/project/organization scopes cannot share entries.
- Invalid/expired/revoked key is rejected before lookup.
- Privacy-token request bypasses cache; existing masking/restoration regression test passes.
- Streaming/tool/multimodal/unsupported requests bypass.
- Cache timeout/outage/corrupt entry falls back to LiteLLM.
- On hit, prove LiteLLM, classifier, router, and provider are not invoked.
- Existing client response contract remains compatible.

## Deliverables
Gateway integration, tests, `EXACT_CACHE_GATEWAY_FLOW.md` with sequence diagram and hit/miss flow, and test report with upstream call counts.

## Protected files
Do not modify `plugins/remote_classifier.py`, `routing-service/**`, routing configuration, `plugins/privacy_hook.py`, `privacy/**`, or the client API contract.
