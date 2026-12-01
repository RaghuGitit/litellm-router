from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from config import ExactCacheSettings


class CacheScopeIdentity(Protocol):
    @property
    def scope_kind(self) -> str:
        ...

    @property
    def scope_value(self) -> str:
        ...


SUPPORTED_REQUEST_FIELDS = frozenset(
    {
        "audio",
        "function_call",
        "functions",
        "frequency_penalty",
        "logit_bias",
        "logprobs",
        "max_completion_tokens",
        "max_tokens",
        "messages",
        "metadata",
        "modalities",
        "model",
        "n",
        "parallel_tool_calls",
        "prediction",
        "presence_penalty",
        "reasoning_effort",
        "response_format",
        "seed",
        "service_tier",
        "stop",
        "stream",
        "stream_options",
        "temperature",
        "tool_choice",
        "tools",
        "top_logprobs",
        "top_p",
        "user",
        "verbosity",
    }
)

UNSUPPORTED_CACHE_FIELDS = frozenset(
    {
        "audio",
        "function_call",
        "functions",
        "modalities",
        "parallel_tool_calls",
        "stream",
        "stream_options",
        "tool_choice",
        "tools",
    }
)

MESSAGE_FIELDS = frozenset({"role", "content", "name"})
UNSUPPORTED_MESSAGE_FIELDS = frozenset({"tool_calls", "tool_call_id", "function_call"})
UNSUPPORTED_MESSAGE_ROLES = frozenset({"tool", "function"})
CLIENT_SUPPLIED_SCOPE_METADATA_FIELDS = frozenset(
    {
        "cache_entry",
        "cache_key",
        "cache_scope",
        "organization_id",
        "org_id",
        "project_id",
        "scope",
        "team_id",
        "tenant",
        "tenant_id",
        "user_id",
    }
)
SUPPORTED_RESPONSE_FORMAT_TYPES = frozenset({"text", "json_object", "json_schema"})


@dataclass(frozen=True)
class ExactCacheKeyResult:
    cacheable: bool
    key: str | None
    digest: str | None
    canonical_bytes: bytes | None
    reason_code: str | None = None


def build_exact_cache_key(
    request_body: Mapping[str, Any],
    identity: CacheScopeIdentity,
    settings: ExactCacheSettings,
) -> ExactCacheKeyResult:
    reason = _bypass_reason(request_body)
    if reason is not None:
        return ExactCacheKeyResult(False, None, None, None, reason)

    canonical = {
        "key_version": settings.key_version,
        "schema_version": settings.schema_version,
        "scope": {
            "kind": identity.scope_kind,
            "value": identity.scope_value,
        },
        "request": _canonicalize({field: request_body[field] for field in sorted(request_body)}),
    }
    canonical_bytes = json.dumps(
        canonical,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    digest = hashlib.sha256(canonical_bytes).hexdigest()
    key = f"{settings.namespace}:exact:{settings.schema_version}:{settings.key_version}:{digest}"
    return ExactCacheKeyResult(True, key, digest, canonical_bytes)


def _bypass_reason(request_body: Mapping[str, Any]) -> str | None:
    unknown_fields = set(request_body) - SUPPORTED_REQUEST_FIELDS
    if unknown_fields:
        return "unknown_output_affecting_field"
    if not isinstance(request_body.get("model"), str) or not request_body.get("model"):
        return "missing_model"
    messages = request_body.get("messages")
    if not isinstance(messages, list) or not messages:
        return "missing_messages"
    metadata = request_body.get("metadata")
    if isinstance(metadata, Mapping) and set(metadata) & CLIENT_SUPPLIED_SCOPE_METADATA_FIELDS:
        return "client_supplied_scope_metadata"
    response_format_reason = _response_format_bypass_reason(request_body.get("response_format"))
    if response_format_reason is not None:
        return response_format_reason
    for field in UNSUPPORTED_CACHE_FIELDS:
        if field in request_body and request_body.get(field) not in (None, False):
            return f"unsupported_{field}"
    for message in messages:
        if not isinstance(message, Mapping):
            return "invalid_message"
        unknown_message_fields = set(message) - MESSAGE_FIELDS - UNSUPPORTED_MESSAGE_FIELDS
        if unknown_message_fields:
            return "unknown_message_field"
        if set(message) & UNSUPPORTED_MESSAGE_FIELDS:
            return "unsupported_message_tooling"
        if message.get("role") in UNSUPPORTED_MESSAGE_ROLES:
            return "unsupported_message_role"
        if message.get("role") not in {"system", "user", "assistant", "developer"}:
            return "unsupported_message_role"
        if "content" not in message:
            return "missing_message_content"
    return None


def _response_format_bypass_reason(response_format: Any) -> str | None:
    if response_format is None:
        return None
    if not isinstance(response_format, Mapping):
        return "unsupported_response_format"
    response_format_type = response_format.get("type")
    if response_format_type not in SUPPORTED_RESPONSE_FORMAT_TYPES:
        return "unsupported_response_format"
    return None


def _canonicalize(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _canonicalize(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_canonicalize(item) for item in value]
    return value
