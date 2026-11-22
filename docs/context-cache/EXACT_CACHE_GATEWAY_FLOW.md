# Exact Cache Gateway Flow

Phase 02 connects exact-cache lookup and admission to the FastAPI gateway while preserving the existing auth and privacy lifecycle.

## Sequence

```mermaid
sequenceDiagram
    participant Client
    participant Gateway
    participant Auth as LiteLLM GET /key/info
    participant Privacy as Privacy Service
    participant Cache as Redis/Valkey
    participant Upstream as LiteLLM /v1/chat/completions

    Client->>Gateway: OpenAI chat completion request
    Gateway->>Auth: Validate bearer key
    Auth-->>Gateway: Trusted LiteLLM identity metadata
    Gateway->>Gateway: Evaluate conservative cache eligibility
    Gateway->>Privacy: Start fresh vault and mask messages
    Privacy-->>Gateway: Masked request scoped to this request
    Gateway->>Gateway: Bypass if placeholders, unknown fields, or unsupported modes
    Gateway->>Gateway: Build canonical key from masked request and trusted scope
    Gateway->>Cache: GET key
    alt Safe hit
        Cache-->>Gateway: Versioned OpenAI-compatible entry
        Gateway-->>Client: Cached JSON response, no prior vault restore
    else Miss, corrupt entry, timeout, or outage
        Gateway->>Upstream: Forward masked request with original bearer key
        Upstream-->>Gateway: Upstream JSON response
        Gateway->>Gateway: Admit only safe complete 200 JSON without placeholders/markers
        Gateway->>Cache: SET versioned entry with bounded TTL
        Gateway->>Privacy: Restore using current request vault
        Gateway-->>Client: Restored upstream response
    end
    Gateway->>Privacy: Cleanup current request vault in finally
```

## Hit Flow

Every request validates the virtual key through LiteLLM before cache lookup. The gateway derives cache scope only from LiteLLM `GET /key/info` metadata and ignores client-supplied identity, tenant, user, or cache-scope hints.

The gateway then starts a fresh privacy request, masks messages, and bypasses cache if masking produced request-scoped privacy placeholders. For eligible no-placeholder requests, it builds an exact canonical key from the masked body, trusted scope, key version, and schema version. A cache hit returns the stored OpenAI-compatible JSON body directly. It never restores using a previous request vault.

## Miss Flow

On miss, corrupt entry, timeout, or backend error, the gateway forwards the masked request and original virtual key to LiteLLM. LiteLLM remains authoritative for existing auth, authorization, classifier, routing, provider, budget, and rate-limit behavior.

The gateway stores only successful JSON responses that are safe for exact replay. Admission rejects privacy placeholders and configured sensitive markers in the masked request or upstream response. The client response still uses the current request's privacy restoration path.

## Bypass Cases

The integration bypasses cache for uncertain authorization parity, missing direct model/route grants, access groups, object permissions, permissions, budgets, rate limits, streaming, tools/functions, multimodal controls, unknown output-affecting fields, privacy placeholders, and configured sensitive markers.

## Headers And Status

Cache entries preserve the successful upstream status code and a small allowlist of response headers: `x-request-id`, `openai-organization`, `openai-processing-ms`, and `openai-version`. Auth headers, keys, cookies, prompts, completions outside the response envelope, vaults, token maps, and PII are not cached.

## Privacy Order

The gateway masks before key generation because the privacy layer owns request-scoped token creation and cleanup. If masking produces placeholders, cache is bypassed. This preserves the validated privacy lifecycle instead of reusing a previous request's vault or weakening PII handling to make a request cacheable.
