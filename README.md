# LiteLLM Router with Privacy and Context Cache Gateway

The main client entry point for the full stack is:

```text
POST http://127.0.0.1:4100/v1/chat/completions
```

The request format is OpenAI-compatible chat completions. The configured model alias is `smart-router`.

## What This Project Solves

This project lets a client send one OpenAI-compatible request to a local gateway while the stack:

1. Validates the incoming LiteLLM virtual key.
2. Masks configured PII or secret-like values before forwarding.
3. Checks whether the request can safely use exact caching.
4. Serves a cache hit from Redis when safe.
5. Forwards cache misses to LiteLLM.
6. Lets LiteLLM classify prompt complexity and route to a configured model.
7. Restores approved privacy tokens in the response before returning to the client.

## Architecture

```mermaid
flowchart LR
    Client[Client application] -->|OpenAI-compatible request| Gateway[Context Cache Gateway<br/>FastAPI :4100]
    Gateway -->|GET /key/info| LiteLLM[LiteLLM Proxy :4000]
    Gateway --> Privacy[Privacy package<br/>mask/restore]
    Gateway --> CachePolicy[Cache eligibility<br/>and admission checks]
    CachePolicy --> Redis[(Redis exact cache :6379)]
    Gateway -->|cache miss: POST /v1/chat/completions| LiteLLM
    LiteLLM --> Hook[plugins/privacy_hook.py]
    LiteLLM --> Router[LiteLLM complexity router]
    Router --> ClassifierPlugin[plugins/remote_classifier.py]
    ClassifierPlugin -->|POST /route| RoutingService[Routing service<br/>FastAPI :8000]
    RoutingService --> OllamaClassifier[Ollama classifier/embed models<br/>host.docker.internal:11434]
    LiteLLM -->|local-llama| OllamaProvider[Ollama local model]
    LiteLLM -->|openai-gpt| OpenAIProvider[OpenAI provider]
    LiteLLM --> Postgres[(Postgres :5432 internal)]
```

## Components

| Component | Path / service | Role |
| --- | --- | --- |
| Context Cache Gateway | `context-cache-gateway/`, service `context-cache-gateway` | Public full-stack entry point on port `4100`. Validates virtual keys through LiteLLM, masks prompts, performs exact-cache lookup/storage, forwards misses to LiteLLM, restores responses. |
| Redis exact cache | service `context-cache-redis` | Redis 7 cache backend for eligible exact chat-completion responses. Published on `127.0.0.1:6379`. |
| LiteLLM Proxy | service `litellm`, `config.yaml`, `Dockerfile.litellm` | OpenAI-compatible LLM proxy on port `4000`. Uses LiteLLM `v1.103.2` base image plus privacy dependencies. |
| Privacy hook | `plugins/privacy_hook.py` | LiteLLM callback that masks before routing and restores non-streaming responses. |
| Privacy package | `privacy/`, `privacy/policies.yaml` | PII/template detection, reversible tokenization, secret redaction, request vault, response restoration. |
| Classifier plugin | `plugins/remote_classifier.py` | LiteLLM custom complexity classifier adapter. Calls the routing service. |
| Routing service | `routing-service/`, service `routing-service` | FastAPI service on port `8000`. Applies rules, embeddings, and local LLM fallback to choose `SIMPLE`, `MEDIUM`, `COMPLEX`, or `REASONING`. |
| Postgres | service `db` | LiteLLM database for models, virtual keys, credentials, and spend logs. |
| Ollama | external host service | Provides local model/classifier/embed endpoints at `http://host.docker.internal:11434`. |
| OpenAI | external provider | Used by the `openai-gpt` LiteLLM model alias through `OPENAI_API_KEY`. |

## Technology Stack

| Area | Technology |
| --- | --- |
| Proxy | LiteLLM `v1.103.2` Docker base image |
| Gateway | Python 3.11, FastAPI, Uvicorn, HTTPX, Redis client |
| Routing service | Python 3.11, FastAPI, Uvicorn, HTTPX, Pydantic |
| Privacy | Microsoft Presidio analyzer/anonymizer, custom regex templates, PyYAML |
| Cache | Redis 7 Alpine |
| Persistence | Postgres 16 |
| Local LLM integration | Ollama at `host.docker.internal:11434` |
| Tests | pytest-compatible Python tests under `tests/` |

## Repository Structure

```text
litellm-router/
|-- .env.example
|-- config.yaml
|-- docker-compose.quickstart.yml
|-- docker-compose.context-cache.yml
|-- Dockerfile.litellm
|-- privacy-requirements.txt
|-- requirements-dev.txt
|-- context-cache-gateway/
|   |-- app.py
|   |-- auth_client.py
|   |-- cache_*.py
|   |-- exact_cache_key.py
|   |-- privacy_adapter.py
|   |-- Dockerfile
|   `-- requirements.txt
|-- plugins/
|   |-- privacy_hook.py
|   `-- remote_classifier.py
|-- privacy/
|   |-- policies.yaml
|   |-- detector.py
|   |-- masker.py
|   |-- response_restorer.py
|   `-- service.py
|-- routing-service/
|   |-- app.py
|   |-- Dockerfile
|   |-- examples.json
|   `-- requirements.txt
|-- tests/
|   |-- context_cache_gateway/
|   `-- privacy/
`-- docs/
    `-- context-cache/
```

## Prerequisites

| Tool / service | Purpose | Minimum / tested version from repo | Required? | Install link |
| --- | --- | --- | --- | --- |
| Docker Desktop | Build and run the full stack. | Compose v2 capable Docker Desktop. | Required for Docker workflow. | https://www.docker.com/products/docker-desktop/ |
| Docker Compose | Compose files are the supported startup path. | Compose v2 syntax. | Required. | Bundled with Docker Desktop. |
| Git | Clone the repository. | Any recent Git. | Required unless you already have the files. | https://git-scm.com/downloads |
| OpenAI API key | Required for `openai-gpt` in `config.yaml`. | Provider-side key. | Required when requests route to OpenAI. | https://platform.openai.com/ |
| Ollama | Local model, classifier, and embedding endpoint. | Must serve models referenced by config/env. | Required for local model/classifier paths. | https://ollama.com/download |
| Python | Local test/dev execution outside Docker. | Python 3.11 is used by project Dockerfiles. | Optional for Docker-only users. | https://www.python.org/downloads/ |

## Environment Configuration

Create `.env` in the project root from the example:

```powershell
Copy-Item .env.example .env
```

Then edit `.env` and replace placeholders.

### Required for the base LiteLLM stack

| Variable | Required? | Default | Used by | Purpose |
| --- | --- | --- | --- | --- |
| `LITELLM_MASTER_KEY` | Required | none | `litellm` | Master/admin key for LiteLLM. |
| `LITELLM_SALT_KEY` | Required | none | `litellm` | LiteLLM salt key. Do not rotate casually after credentials are stored. |
| `OPENAI_API_KEY` | Required for OpenAI model | none | `litellm`, `config.yaml` | API key for `openai-gpt`. |
| `POSTGRES_PASSWORD` | Optional | `litellm` | `db`, `litellm` | Postgres password. |
| `LITELLM_BIND` | Optional | empty | `litellm` port mapping | Host bind prefix, for example `127.0.0.1:`. |
| `LITELLM_PORT` | Optional | `4000` | `litellm` port mapping | Host port for LiteLLM. |
| `PRIVACY_LAYER_ENABLED` | Optional | `true` | LiteLLM privacy hook | Enables/disables LiteLLM privacy hook. |
| `ROUTER_EXAMPLES_HOST_PATH` | Optional | `./routing-service/examples.json` | `routing-service` mount | Host path for dynamic classifier examples. |

### Required/optional for the context-cache gateway

| Variable | Required? | Default | Used by | Purpose |
| --- | --- | --- | --- | --- |
| `LITELLM_INTERNAL_URL` | Optional in Compose | `http://litellm:4000` | gateway | Internal LiteLLM URL. |
| `GATEWAY_BIND` | Optional | `127.0.0.1:` | gateway port mapping | Host bind prefix for gateway. |
| `GATEWAY_PORT` | Optional | `4100` | gateway | Host/container gateway port. |
| `GATEWAY_HTTP_TIMEOUT_SECONDS` | Optional | `30` | gateway | HTTP timeout for LiteLLM auth/forward calls. |
| `LOG_LEVEL` | Optional | `INFO` | gateway/routing service | Python logging level. |
| `CACHE_BACKEND` | Optional | Compose sets `redis`; code default is `disabled` | gateway | Cache backend. Supported values include `redis`, `valkey`, `disabled`, `none`, `off`. |
| `CACHE_REDIS_URL` | Optional | `redis://context-cache-redis:6379/0` | gateway | Redis/Valkey connection URL. |
| `CACHE_NAMESPACE` | Optional | `litellm-router` | gateway | Cache key namespace. |
| `CACHE_KEY_VERSION` | Optional | `v1` | gateway | Cache key version. |
| `CACHE_SCHEMA_VERSION` | Optional | `v1` | gateway | Cache entry schema version. |
| `CACHE_DEFAULT_TTL_SECONDS` | Optional | `300` | gateway | Stored response TTL. |
| `CACHE_MIN_TTL_SECONDS` | Optional | `1` | gateway | Minimum accepted TTL for serialized entries. |
| `CACHE_MAX_TTL_SECONDS` | Optional | `86400` | gateway | Maximum accepted TTL for serialized entries. |
| `CACHE_MAX_ENTRY_BYTES` | Optional | `1048576` | gateway | Maximum serialized cache entry size. |
| `CACHE_OPERATION_TIMEOUT_SECONDS` | Optional | `1.0` | gateway | Redis operation timeout. |
| `CACHE_SENSITIVE_MARKERS` | Optional | empty | gateway | Comma-separated markers that block cache admission. |

`context-cache-gateway/cache.env.example` contains cache-focused example values.

## Model and Routing Configuration

The LiteLLM config file is [`config.yaml`](config.yaml).

Configured public model:

| Model alias | Behavior |
| --- | --- |
| `smart-router` | Uses LiteLLM `auto_router/complexity_router` and custom classifier plugin. |

Current tier mapping:

| Tier | Target model alias |
| --- | --- |
| `SIMPLE` | `openai-gpt` |
| `MEDIUM` | `local-llama` |
| `COMPLEX` | `openai-gpt` |
| `REASONING` | `openai-gpt` |

Provider aliases:

| Alias | LiteLLM model |
| --- | --- |
| `openai-gpt` | `openai/gpt-5.2` |
| `local-llama` | `ollama/qwen3.5:0.8b` at `http://host.docker.internal:11434` |

The routing service also uses:

- `OLLAMA_CLASSIFIER_MODEL=qwen3.5:0.8b` from Compose.
- `OLLAMA_EMBED_MODEL=nomic-embed-text` by code default.

Make sure these Ollama models are available locally before expecting local routing/classification paths to work.

## Start the Full Stack with Docker

Use both Compose files for the complete gateway + cache + LiteLLM stack:

```powershell
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml up --build -d
```

This starts:

- `context-cache-gateway`
- `context-cache-redis`
- `litellm`
- `routing-service`
- `db`

Check service status:

```powershell
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml ps
```

View logs:

```powershell
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml logs -f
```

View one service:

```powershell
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml logs -f context-cache-gateway
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml logs -f litellm
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml logs -f routing-service
```

Stop services:

```powershell
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml down
```

Restart after config changes:

```powershell
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml up --build -d
```

Clean reset, including the Postgres volume:

```powershell
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml down -v
```

## Ports and Health Checks

| Service | Host port | Health / verification |
| --- | --- | --- |
| Context Cache Gateway | `127.0.0.1:4100` by default | `GET http://127.0.0.1:4100/health` returns `{"status":"ok"}`. |
| LiteLLM Proxy | `4000` by default | LiteLLM exposes health endpoints such as `/health/liveliness`; the project does not define a Compose health check for this service. |
| Routing Service | `8000` | `GET http://localhost:8000/health` returns `{"status":"ok","policy_version":"hybrid-v1"}`. |
| Redis cache | `127.0.0.1:6379` | `docker compose ... exec context-cache-redis redis-cli ping` should return `PONG`. |
| Postgres | internal only | Compose health check uses `pg_isready -U litellm`. |

PowerShell checks:

```powershell
curl.exe http://127.0.0.1:4100/health
curl.exe http://localhost:8000/health
curl.exe http://localhost:4000/health/liveliness
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml exec context-cache-redis redis-cli ping
```

## Create or Obtain a LiteLLM Virtual Key

The context-cache gateway does not use `LITELLM_MASTER_KEY` as its normal client credential. It expects the incoming bearer token to be an existing LiteLLM virtual key and validates it by calling:

```text
GET {LITELLM_INTERNAL_URL}/key/info
Authorization: Bearer <same-client-virtual-key>
```

For cache hits to be eligible, the virtual key metadata must be conservative enough for the gateway to prove authorization:

- `status` must be `active`.
- The requested model, such as `smart-router`, must be directly allowed or covered by `all-proxy-models`.
- If `allowed_routes` is present, it must include `/v1/chat/completions`.
- A `user_id` should be present for user-scoped cache entries.
- Budget/rate-limit/object-permission/access-group fields cause cache bypass.

The repository includes a probe script, `docs/context-cache/phase_0a_key_info_probe.py`, which uses LiteLLM `POST /key/generate` and `POST /key/delete` for synthetic test keys. The repo does not provide a production bootstrap script for virtual keys.

## Test the Application with cURL

### Windows PowerShell

Replace `<LITELLM_VIRTUAL_KEY>` with a valid LiteLLM virtual key, not the raw OpenAI key.

```powershell
$env:LITELLM_VIRTUAL_KEY = "<LITELLM_VIRTUAL_KEY>"

curl.exe -X POST "http://127.0.0.1:4100/v1/chat/completions" `
  -H "Authorization: Bearer $env:LITELLM_VIRTUAL_KEY" `
  -H "Content-Type: application/json" `
  -d "{`"model`":`"smart-router`",`"messages`":[{`"role`":`"user`",`"content`":`"Explain what context caching is. Email alice@example.com should be protected.`"}],`"temperature`":0}"
```

Expected successful shape:

```json
{
  "id": "chatcmpl-...",
  "object": "chat.completion",
  "created": 1234567890,
  "model": "...",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "..."
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {}
}
```

### Linux/macOS

```bash
export LITELLM_VIRTUAL_KEY="<LITELLM_VIRTUAL_KEY>"

curl -X POST "http://127.0.0.1:4100/v1/chat/completions" \
  -H "Authorization: Bearer ${LITELLM_VIRTUAL_KEY}" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "smart-router",
    "messages": [
      {
        "role": "user",
        "content": "Explain what context caching is. Email alice@example.com should be protected."
      }
    ],
    "temperature": 0
  }'
```

If you receive `401`, inspect whether the key is active and accepted by LiteLLM `/key/info`. If you receive `503`, inspect the gateway and LiteLLM logs.

## Cache Behavior

The context-cache gateway only caches exact, eligible responses.

Cache is bypassed for requests with:

- `stream: true`
- tool calls or tool-related message fields
- multimodal/audio fields
- unknown output-affecting fields
- unsupported message roles
- client-supplied scope metadata such as `user_id`, `tenant_id`, `cache_key`, or `cache_scope`
- privacy placeholders, secret markers, or configured sensitive markers
- virtual-key metadata that cannot prove stable user-scoped authorization

Cache hits avoid downstream LiteLLM, classifier, routing-service, and provider calls. Cache misses forward the masked request to LiteLLM with the original virtual key.

Cache configuration is controlled by `CACHE_*` environment variables. Redis is enabled in `docker-compose.context-cache.yml` with:

```text
CACHE_BACKEND=redis
CACHE_REDIS_URL=redis://context-cache-redis:6379/0
CACHE_DEFAULT_TTL_SECONDS=300
```

To disable cache while keeping the gateway:

```env
CACHE_BACKEND=disabled
```

## Privacy Configuration

Privacy policy lives at:

```text
privacy/policies.yaml
```

The privacy layer supports:

- reversible tokenization for enabled structured PII/templates
- redaction for secrets
- configurable custom regex templates
- streaming rejection while privacy is enabled
- request-scoped in-memory token vaults

Important current settings:

- `PRIVACY_LAYER_ENABLED=true` by default in Compose.
- `PRIVACY_POLICY_PATH=/app/privacy/policies.yaml`.
- Person/location NER is disabled by default in the policy. Structured entities and configured regex templates are active.

Review `config.yaml` before sensitive use. The current file has:

```yaml
general_settings:
  store_prompts_in_spend_logs: true
litellm_settings:
  turn_off_message_logging: false
```

That is the actual repository state. For stricter privacy retention, review those LiteLLM settings and the implications documented in `PRIVACY_LAYER.md`.

## Classifier and Routing Configuration

The routing service endpoint is:

```text
POST http://routing-service:8000/route
```

The LiteLLM classifier plugin uses:

```text
ROUTER_SERVICE_URL=http://routing-service:8000/route
```

The routing service classification stages are:

1. Rule classifier.
2. Embedding prototype classifier using `OLLAMA_EMBED_MODEL`, default `nomic-embed-text`.
3. Local LLM classifier using `OLLAMA_CLASSIFIER_MODEL`, Compose value `qwen3.5:0.8b`.
4. Fallback tier from `ROUTER_FALLBACK_TIER`, code default `MEDIUM`.

Classifier examples are loaded from the mounted file:

```text
${ROUTER_EXAMPLES_HOST_PATH:-./routing-service/examples.json}:/config/examples.json:ro
```

The routing service reloads that file dynamically based on file modification time.

## Local Development and Tests

Create a local Python environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
python -m pip install -r privacy-requirements.txt
python -m pip install -r context-cache-gateway/requirements.txt
python -m pip install -r routing-service/requirements.txt
```

Run tests:

```powershell
python -m pytest tests
```

The tests include:

- privacy masking/restoration/isolation
- gateway authentication behavior
- exact cache key construction
- Redis cache backend behavior with fakes
- cache admission privacy and scope checks
- gateway exact-cache integration behavior

## Troubleshooting

### Gateway returns `401`

The bearer token was missing, invalid, inactive, blocked, or rejected by LiteLLM `/key/info`.

Check:

```powershell
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml logs context-cache-gateway
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml logs litellm
```

### Gateway returns `503`

LiteLLM auth or forwarding is unavailable, or the upstream call timed out.

Check:

- `LITELLM_INTERNAL_URL`
- LiteLLM container status
- routing-service health
- Ollama availability on the host
- `GATEWAY_HTTP_TIMEOUT_SECONDS`

### Routing service is unhealthy

Check:

```powershell
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml logs routing-service
curl.exe http://localhost:8000/health
```

### OpenAI calls fail

Check:

- `OPENAI_API_KEY` is set in `.env`.
- `config.yaml` model alias `openai-gpt` points to the intended model.
- The virtual key is authorized for `smart-router`.

### Local Ollama paths fail

Check:

- Ollama is running on the host.
- `http://host.docker.internal:11434` is reachable from Docker.
- Required models are pulled locally, including `qwen3.5:0.8b` and `nomic-embed-text` if using embedding classification.

## Security Notes

- Do not commit `.env`; it is ignored by `.gitignore`.
- Do not put real secrets in test prompts.
- The context-cache gateway does not store virtual keys in cache entries.
- Redis keys are SHA-256 digests of canonicalized request/scope data, not raw prompts.
- Cache admission rejects privacy placeholders and secret-like markers.
- LiteLLM remains authoritative on cache misses for auth, routing, budgets, rate limits, and provider invocation.
- Cache hits intentionally skip downstream LiteLLM/provider calls, so cache admission is conservative.

## Validation Performed While Writing This README

Executed:

```powershell
docker compose -f docker-compose.quickstart.yml config --services
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml config --services
docker compose -f docker-compose.quickstart.yml -f docker-compose.context-cache.yml config --quiet
```

Verified services from Compose:

```text
db
routing-service
litellm
context-cache-redis
context-cache-gateway
```

Not executed while writing this README:

- Full `docker compose up`.
- Live gateway cURL call.
- Live OpenAI call.
- Live Ollama inference call.

Those require local Docker runtime state, a valid LiteLLM virtual key, provider credentials, and local Ollama models.
