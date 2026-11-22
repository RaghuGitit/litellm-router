# Phase 0B — Context Cache Gateway Skeleton and Authentication Integration

## Objective

Implement an independent FastAPI Context Cache Gateway in front of the existing LiteLLM 1.103.2 deployment.

The gateway must preserve the existing client virtual-key contract and reuse the existing PrivacyService.

This phase implements authentication, privacy processing and transparent forwarding only.

**Do not implement Redis, Qdrant, exact caching or semantic caching in this phase.**

## Absolute constraints

Do not modify:

- `plugins/remote_classifier.py`
- `routing-service/**`
- `config.yaml` routing tiers, aliases, classifier configuration or provider routing
- `plugins/privacy_hook.py`
- `privacy/**`
- Existing client request/response contract

Do not duplicate LiteLLM authentication logic.

Do not introduce a second virtual-key database.

Do not trust client-supplied identity fields or arbitrary identity headers.

Do not change PII token generation or restoration behaviour.

Do not use monkey-patching or undocumented LiteLLM internals.

## Task 1 — Gateway project structure

Create an independent service under:

`context-cache-gateway/`

Suggested structure:

- `app.py`
- `config.py`
- `auth_client.py`
- `identity.py`
- `authorization.py`
- `privacy_adapter.py`
- `litellm_client.py`
- `requirements.txt`
- `Dockerfile`

Add focused tests under:

`tests/context_cache_gateway/`

Use FastAPI, httpx, Pydantic and the existing privacy requirements.

Use the same Python runtime as the existing deployment where compatible.

## Task 2 — LiteLLM authentication

Implement an HTTP client that calls:

`GET /key/info`

Use the incoming client's existing virtual key as the Bearer token.

Do not use the LiteLLM master key for self-validation.

Requirements:

1. Accept only successful HTTP 200 responses.
2. Require `info.status == "active"`.
3. Reject invalid, revoked, expired and blocked keys.
4. Use a strict timeout.
5. Never log the virtual key.
6. Never include the virtual key in exception messages.
7. Do not cache authentication results in this phase.
8. Do not trust request-body identity or client-provided identity headers.
9. Fail closed if LiteLLM authentication is unavailable.

Preserve the original key for forwarding to LiteLLM after privacy masking.

## Task 3 — Trusted identity

Build an immutable internal identity structure using only fields returned by LiteLLM.

Potential fields:

- key hash
- user ID
- team ID
- organization ID
- project ID
- models
- allowed routes
- permissions
- object permissions
- status
- expiry
- relevant budget/rate-limit restrictions

Do not invent missing values.

Implement scope selection:

ORGANIZATION -> PROJECT -> TEAM -> USER -> KEY

If all higher-level identity values are absent, use the authenticated key hash.

## Task 4 — Conservative cache eligibility policy

There is no cache yet, but implement and test the authorization eligibility function for the future cache.

The function must return:

- eligible boolean
- reason code
- relevant trusted identity

Default to not eligible.

Do not mark a request cache eligible if:

- key status is not active;
- requested model authorization cannot be proven;
- requested route authorization cannot be proven;
- inherited permissions are ambiguous;
- access-group permissions are involved and not fully understood;
- wildcard model grants are not explicitly supported;
- object permissions are ambiguous;
- budget or rate-limit enforcement would be bypassed;
- the request uses unsupported endpoint features.

LiteLLM must remain responsible for final authorization on forwarded requests.

Do not reject a valid request merely because it is not cache eligible. Forward it normally to LiteLLM.

## Task 5 — PrivacyService adapter

Import and reuse the existing:

`privacy.service.PrivacyService`

Do not copy privacy detection, masking, token vault or response restoration code.

Create a thin adapter that:

1. Creates a unique request ID.
2. Starts a request vault.
3. Masks request messages.
4. Returns sanitized messages and request context.
5. Restores the response using the same request context.
6. Cleans up in a `finally` block.

Use one PrivacyService instance per worker.

Do not store request vaults outside the gateway process.

Do not store request vaults in any cache or persistent storage.

Install `privacy-requirements.txt` dependencies in the gateway container.

Follow the existing privacy policy for unsupported call types and streaming.

Fail closed on privacy initialization, masking or restoration failures.

## Task 6 — LiteLLM forwarding

Implement forwarding to the existing LiteLLM endpoint.

For the initial release:

- Support non-streaming `POST /v1/chat/completions`.
- Preserve the original virtual key in the Authorization header.
- Forward sanitized messages.
- Preserve model and generation parameters.
- Preserve supported request headers only when appropriate.
- Do not forward client-supplied identity metadata as trusted metadata.
- Do not alter the existing LiteLLM configuration.

Let LiteLLM perform normal authentication, classifier execution, routing, budget checks and provider invocation.

## Task 7 — Response handling

Return an OpenAI-compatible response.

Test:

- Successful chat completion.
- Provider error.
- Authentication error.
- Authorization error.
- Privacy error.
- Invalid request.
- Unexpected upstream response.

Preserve appropriate HTTP status codes and error structures.

Do not cache any responses.

Ensure privacy restoration occurs only within the originating request vault.

## Task 8 — Streaming and tool calls

Do not implement streaming or tool-call caching.

Follow the existing privacy policy's streaming restrictions.

If a request cannot be handled safely, reject it consistently with the existing privacy behaviour rather than bypassing privacy.

Document unsupported features.

## Task 9 — Compose integration

Create a new Compose overlay:

`docker-compose.context-cache.yml`

Do not modify `docker-compose.quickstart.yml`.

Add the gateway service to the existing network.

Use environment variables for:

- LiteLLM internal URL
- Privacy policy path
- Gateway host and port
- HTTP timeout
- Log level

Do not commit secrets.

The gateway must be able to access the existing privacy policy and requirements.

Do not expose unnecessary ports.

## Task 10 — Tests

Create unit and integration tests for:

- Valid key.
- Invalid key.
- Revoked key.
- Expired key.
- Missing identity fields.
- Team/project/user/key scope selection.
- Restricted model.
- Restricted route.
- Ambiguous authorization.
- Budget/rate-limit bypass.
- Basic privacy masking.
- Response restoration.
- Concurrent requests.
- Cleanup on exceptions.
- Cleanup on cancellation.
- LiteLLM forwarding.
- OpenAI-compatible response.
- Provider errors.
- Virtual-key redaction in logs.

Use synthetic keys and synthetic PII only.

Do not call real paid providers in unit tests.

## Task 11 — End-to-end verification

Run the existing LiteLLM stack without the gateway and record its baseline behaviour.

Then start the gateway using the new Compose overlay.

Verify that:

1. Existing clients can change their base URL to the gateway.
2. The same virtual key works.
3. Invalid keys are rejected.
4. Sanitized requests reach LiteLLM.
5. Existing classifier and routing service continue to work.
6. Responses are restored correctly.
7. The original direct LiteLLM endpoint still works.
8. No protected files were changed.

## Deliverables

Create:

- `docs/context-cache/PHASE_0B_IMPLEMENTATION.md`
- `docs/context-cache/PHASE_0B_TEST_RESULTS.md`
- `docs/context-cache/PHASE_0B_SECURITY_REVIEW.md`

Report all modified and new files.

Report test commands and actual results.

## Stop conditions

Do not implement any cache backend or cache lookup.

Do not modify protected files.

If LiteLLM authentication or privacy integration fails, stop and report the failure rather than weakening the security constraints.