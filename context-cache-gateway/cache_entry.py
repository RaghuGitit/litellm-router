from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Mapping

from config import ExactCacheSettings


class CacheEntryRejected(Exception):
    pass


@dataclass(frozen=True)
class CacheEntry:
    status_code: int
    headers: dict[str, str]
    response: dict[str, Any]
    metadata: dict[str, Any]


ENTRY_FIELDS = frozenset({"schema_version", "status_code", "headers", "response", "metadata"})
METADATA_FIELDS = frozenset({"created_at_unix", "ttl_seconds", "scope_kind", "key_version"})


def serialize_cache_entry(
    response: Mapping[str, Any],
    *,
    settings: ExactCacheSettings,
    ttl_seconds: int,
    scope_kind: str,
    status_code: int = 200,
    headers: Mapping[str, str] | None = None,
) -> bytes:
    _validate_ttl(settings, ttl_seconds)
    if status_code < 200 or status_code >= 300:
        raise CacheEntryRejected("cache entry status must be a successful response")
    entry = {
        "schema_version": settings.schema_version,
        "status_code": status_code,
        "headers": dict(headers or {}),
        "response": dict(response),
        "metadata": {
            "created_at_unix": int(time.time()),
            "ttl_seconds": ttl_seconds,
            "scope_kind": scope_kind,
            "key_version": settings.key_version,
        },
    }
    payload = json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(payload) > settings.max_entry_bytes:
        raise CacheEntryRejected("cache entry exceeds maximum serialized size")
    return payload


def deserialize_cache_entry(payload: bytes, *, expected_schema_version: str) -> CacheEntry | None:
    try:
        raw = json.loads(payload.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    if set(raw) != ENTRY_FIELDS:
        return None
    if raw.get("schema_version") != expected_schema_version:
        return None
    response = raw.get("response")
    metadata = raw.get("metadata")
    status_code = raw.get("status_code")
    headers = raw.get("headers", {})
    if not isinstance(status_code, int) or status_code < 200 or status_code >= 300:
        return None
    if not isinstance(headers, dict) or not all(isinstance(key, str) and isinstance(value, str) for key, value in headers.items()):
        return None
    if not isinstance(response, dict) or not isinstance(metadata, dict):
        return None
    if set(metadata) != METADATA_FIELDS:
        return None
    return CacheEntry(status_code=status_code, headers=headers, response=response, metadata=metadata)


def _validate_ttl(settings: ExactCacheSettings, ttl_seconds: int) -> None:
    if ttl_seconds < settings.min_ttl_seconds:
        raise CacheEntryRejected("cache ttl is below configured minimum")
    if ttl_seconds > settings.max_ttl_seconds:
        raise CacheEntryRejected("cache ttl is above configured maximum")
