from __future__ import annotations

import json

import pytest

from cache_entry import CacheEntryRejected, deserialize_cache_entry, serialize_cache_entry
from config import ExactCacheSettings


def settings(**overrides):
    values = {
        "backend": "redis",
        "redis_url": "redis://cache:6379/0",
        "namespace": "litellm-router",
        "key_version": "v1",
        "schema_version": "v1",
        "default_ttl_seconds": 300,
        "min_ttl_seconds": 10,
        "max_ttl_seconds": 600,
        "max_entry_bytes": 100000,
        "operation_timeout_seconds": 1.0,
        "sensitive_markers": (),
    }
    values.update(overrides)
    return ExactCacheSettings(**values)


def response():
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 123,
        "model": "gpt-test",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    }


def test_serialization_round_trip():
    payload = serialize_cache_entry(response(), settings=settings(), ttl_seconds=60, scope_kind="USER")
    entry = deserialize_cache_entry(payload, expected_schema_version="v1")

    assert entry is not None
    assert entry.status_code == 200
    assert entry.headers == {}
    assert entry.response["choices"][0]["message"]["content"] == "ok"
    assert entry.metadata["ttl_seconds"] == 60
    assert entry.metadata["scope_kind"] == "USER"


def test_ttl_bounds_are_enforced():
    with pytest.raises(CacheEntryRejected):
        serialize_cache_entry(response(), settings=settings(), ttl_seconds=1, scope_kind="USER")
    with pytest.raises(CacheEntryRejected):
        serialize_cache_entry(response(), settings=settings(), ttl_seconds=601, scope_kind="USER")


def test_max_serialized_entry_size_is_enforced():
    with pytest.raises(CacheEntryRejected):
        serialize_cache_entry(response(), settings=settings(max_entry_bytes=10), ttl_seconds=60, scope_kind="USER")


def test_corrupt_or_unknown_schema_entries_are_misses():
    payload = serialize_cache_entry(response(), settings=settings(), ttl_seconds=60, scope_kind="USER")

    assert deserialize_cache_entry(b"not-json", expected_schema_version="v1") is None
    assert deserialize_cache_entry(payload, expected_schema_version="v2") is None


def test_unexpected_entry_or_metadata_fields_are_misses():
    payload = serialize_cache_entry(response(), settings=settings(), ttl_seconds=60, scope_kind="USER")
    raw = json.loads(payload.decode("utf-8"))
    raw["unexpected"] = True

    assert deserialize_cache_entry(json.dumps(raw).encode("utf-8"), expected_schema_version="v1") is None

    raw = json.loads(payload.decode("utf-8"))
    raw["metadata"]["unexpected"] = True

    assert deserialize_cache_entry(json.dumps(raw).encode("utf-8"), expected_schema_version="v1") is None
