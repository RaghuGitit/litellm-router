from __future__ import annotations

import logging
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from auth_client import AuthenticationRejected, AuthenticationUnavailable, LiteLLMAuthClient
from authorization import evaluate_cache_eligibility
from cache_backend import CacheBackend, CacheBackendError
from cache_entry import CacheEntry, CacheEntryRejected, deserialize_cache_entry, serialize_cache_entry
from cache_factory import build_cache_backend
from config import ExactCacheSettings, settings
from exact_cache_key import ExactCacheKeyResult, build_exact_cache_key
from litellm_client import LiteLLMForwardClient
from privacy_adapter import PrivacyAdapter, PrivacyRequestContext
from privacy_guard import inspect_cache_admission

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
_LOG_DATE_FORMAT = "%Y-%m-%dT%H:%M:%S%z"
logging.basicConfig(level=settings.log_level, format=_LOG_FORMAT, datefmt=_LOG_DATE_FORMAT)
for handler in logging.getLogger().handlers:
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_LOG_DATE_FORMAT))

log = logging.getLogger("context-cache-gateway")

app = FastAPI(title="Context Cache Gateway", version="0.1.0")
auth_client = LiteLLMAuthClient(settings.litellm_base_url, settings.http_timeout_seconds)
litellm_client = LiteLLMForwardClient(settings.litellm_base_url, settings.http_timeout_seconds)
privacy_adapter = PrivacyAdapter()
exact_cache_settings = ExactCacheSettings.from_env()
cache_backend = build_cache_backend(exact_cache_settings)

_CACHEABLE_RESPONSE_HEADERS = frozenset(
    {
        "openai-organization",
        "openai-processing-ms",
        "openai-version",
        "x-request-id",
    }
)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    authorization: str | None = Header(default=None),
) -> Response:
    virtual_key = _bearer_token(authorization)
    body = await _read_json_body(request)
    try:
        identity = await auth_client.validate_virtual_key(virtual_key)
    except AuthenticationRejected as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.payload or {"error": {"message": "Authentication rejected", "type": exc.reason}},
        )
    except AuthenticationUnavailable as exc:
        return JSONResponse(
            status_code=503,
            content={"error": {"message": str(exc), "type": "authentication_unavailable"}},
        )
    eligibility = evaluate_cache_eligibility(
        identity,
        route="/v1/chat/completions",
        model=body.get("model") if isinstance(body.get("model"), str) else None,
        request_body=body,
    )
    log.debug(
        "cache_eligibility eligible=%s reason=%s scope=%s",
        eligibility.eligible,
        eligibility.reason_code,
        identity.scope_kind,
    )

    context: PrivacyRequestContext | None = None
    try:
        masked = privacy_adapter.mask_chat_completion(body)
        context = masked.context
        cache_key = _cache_key_for_request(masked.body, identity, eligibility.eligible)
        if cache_key is not None:
            cached = await _cache_get(cache_key)
            if cached is not None:
                log.debug(
                    "cache_hit schema=%s key_version=%s status_code=%s",
                    exact_cache_settings.schema_version,
                    exact_cache_settings.key_version,
                    cached.status_code,
                )
                return JSONResponse(status_code=cached.status_code, content=cached.response, headers=cached.headers)
            log.debug(
                "cache_miss_forwarding_upstream schema=%s key_version=%s",
                exact_cache_settings.schema_version,
                exact_cache_settings.key_version,
            )

        upstream = await litellm_client.forward_chat_completion(virtual_key, masked.body)
        if upstream.json_body is None:
            return JSONResponse(
                status_code=502,
                content={
                    "error": {
                        "message": "LiteLLM returned a non-JSON response",
                        "type": "upstream_invalid_response",
                    }
                },
            )
        if cache_key is not None and _response_is_cacheable(upstream):
            await _cache_set(cache_key, masked.body, upstream, identity.scope_kind)
        restored = privacy_adapter.restore_response(upstream.json_body, context)
        return JSONResponse(status_code=upstream.status_code, content=restored, headers=_cacheable_headers(upstream.headers))
    except HTTPException:
        raise
    except httpx.HTTPError:
        log.warning("litellm_forward_failed")
        return JSONResponse(
            status_code=503,
            content={"error": {"message": "LiteLLM upstream unavailable", "type": "upstream_unavailable"}},
        )
    except Exception:
        log.exception("gateway_processing_failed")
        return JSONResponse(
            status_code=500,
            content={"error": {"message": "Gateway processing failed", "type": "gateway_error"}},
        )
    finally:
        if context is not None:
            privacy_adapter.cleanup(context)


def _bearer_token(header: str | None) -> str:
    if not header or not header.lower().startswith("bearer "):
        raise HTTPException(
            status_code=401,
            detail={"error": {"message": "Missing bearer token", "type": "authentication_error"}},
        )
    token = header[7:].strip()
    if not token:
        raise HTTPException(
            status_code=401,
            detail={"error": {"message": "Missing bearer token", "type": "authentication_error"}},
        )
    return token


async def _read_json_body(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail={"error": {"message": "Invalid JSON", "type": "invalid_request_error"}}) from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail={"error": {"message": "Expected JSON object", "type": "invalid_request_error"}})
    return body


def _cache_key_for_request(
    masked_body: dict[str, Any],
    identity: Any,
    eligible: bool,
) -> ExactCacheKeyResult | None:
    if cache_backend is None:
        log.debug("cache_bypass reason=backend_disabled")
        return None
    if not eligible:
        log.debug("cache_bypass reason=eligibility_failed")
        return None
    admission = inspect_cache_admission(
        masked_body,
        {},
        sensitive_markers=exact_cache_settings.sensitive_markers,
    )
    if not admission.allowed:
        log.debug("cache_bypass reason=%s", admission.reason_code)
        return None
    cache_key = build_exact_cache_key(masked_body, identity, exact_cache_settings)
    if not cache_key.cacheable:
        log.debug("cache_bypass reason=%s", cache_key.reason_code)
        return None
    log.debug(
        "cache_lookup_ready scope=%s schema=%s key_version=%s",
        identity.scope_kind,
        exact_cache_settings.schema_version,
        exact_cache_settings.key_version,
    )
    return cache_key


async def _cache_get(cache_key: ExactCacheKeyResult) -> CacheEntry | None:
    backend = _active_cache_backend()
    if backend is None or cache_key.key is None:
        return None
    log.debug(
        "cache_lookup_start schema=%s key_version=%s",
        exact_cache_settings.schema_version,
        exact_cache_settings.key_version,
    )
    try:
        payload = await backend.get(cache_key.key)
    except CacheBackendError:
        log.warning("cache_lookup_failed")
        log.debug("cache_miss reason=backend_error")
        return None
    if payload is None:
        log.debug("cache_miss reason=not_found")
        return None
    entry = deserialize_cache_entry(payload, expected_schema_version=exact_cache_settings.schema_version)
    if entry is None:
        log.warning("cache_entry_unusable")
        log.debug("cache_miss reason=entry_unusable")
        return None
    admission = inspect_cache_admission(
        {},
        entry.response,
        sensitive_markers=exact_cache_settings.sensitive_markers,
    )
    if not admission.allowed:
        log.warning("cache_entry_unsafe")
        log.debug("cache_miss reason=entry_unsafe")
        return None
    return entry


async def _cache_set(
    cache_key: ExactCacheKeyResult,
    masked_body: dict[str, Any],
    upstream: Any,
    scope_kind: str,
) -> None:
    backend = _active_cache_backend()
    if backend is None or cache_key.key is None or upstream.json_body is None:
        log.debug("cache_store_bypass reason=backend_or_key_unavailable")
        return
    admission = inspect_cache_admission(
        masked_body,
        upstream.json_body,
        sensitive_markers=exact_cache_settings.sensitive_markers,
    )
    if not admission.allowed:
        log.debug("cache_store_bypass reason=%s", admission.reason_code)
        return
    try:
        payload = serialize_cache_entry(
            upstream.json_body,
            settings=exact_cache_settings,
            ttl_seconds=exact_cache_settings.default_ttl_seconds,
            scope_kind=scope_kind,
            status_code=upstream.status_code,
            headers=_cacheable_headers(upstream.headers),
        )
        await backend.set(cache_key.key, payload, exact_cache_settings.default_ttl_seconds)
        log.debug(
            "cache_store_success schema=%s key_version=%s ttl_seconds=%s",
            exact_cache_settings.schema_version,
            exact_cache_settings.key_version,
            exact_cache_settings.default_ttl_seconds,
        )
    except (CacheBackendError, CacheEntryRejected):
        log.warning("cache_store_failed")


def _active_cache_backend() -> CacheBackend | None:
    return cache_backend


def _response_is_cacheable(upstream: Any) -> bool:
    body = upstream.json_body
    return (
        upstream.status_code == 200
        and isinstance(body, dict)
        and body.get("object") == "chat.completion"
        and isinstance(body.get("choices"), list)
    )


def _cacheable_headers(headers: dict[str, str]) -> dict[str, str]:
    return {
        key: value
        for key, value in headers.items()
        if key.lower() in _CACHEABLE_RESPONSE_HEADERS
    }


