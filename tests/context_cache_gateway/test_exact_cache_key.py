from __future__ import annotations

from config import ExactCacheSettings
from exact_cache_key import build_exact_cache_key
from identity import TrustedIdentity


def settings(**overrides):
    values = {
        "backend": "redis",
        "redis_url": "redis://cache:6379/0",
        "namespace": "litellm-router",
        "key_version": "v1",
        "schema_version": "v1",
        "default_ttl_seconds": 300,
        "min_ttl_seconds": 1,
        "max_ttl_seconds": 86400,
        "max_entry_bytes": 100000,
        "operation_timeout_seconds": 1.0,
        "sensitive_markers": (),
    }
    values.update(overrides)
    return ExactCacheSettings(**values)


def identity(**overrides):
    values = {"key_hash": "key-hash", "status": "active", "user_id": "user-1"}
    values.update(overrides)
    return TrustedIdentity(**values)


def request(**overrides):
    values = {
        "model": "gpt-test",
        "messages": [{"role": "user", "content": "hello"}],
        "temperature": 0,
        "top_p": 1,
        "max_tokens": 64,
    }
    values.update(overrides)
    return values


def test_canonicalization_is_stable_despite_json_key_order():
    first = request(response_format={"type": "json_schema", "json_schema": {"name": "x", "schema": {"b": 2, "a": 1}}})
    second = {
        "max_tokens": 64,
        "top_p": 1,
        "temperature": 0,
        "messages": [{"content": "hello", "role": "user"}],
        "response_format": {"json_schema": {"schema": {"a": 1, "b": 2}, "name": "x"}, "type": "json_schema"},
        "model": "gpt-test",
    }

    first_key = build_exact_cache_key(first, identity(), settings())
    second_key = build_exact_cache_key(second, identity(), settings())

    assert first_key.cacheable
    assert first_key.key == second_key.key
    assert first_key.canonical_bytes == second_key.canonical_bytes


def test_output_affecting_inputs_change_keys():
    base = build_exact_cache_key(request(), identity(), settings()).key

    assert build_exact_cache_key(request(messages=[{"role": "user", "content": "goodbye"}]), identity(), settings()).key != base
    assert build_exact_cache_key(request(model="other-model"), identity(), settings()).key != base
    assert build_exact_cache_key(request(temperature=0.7), identity(), settings()).key != base
    assert build_exact_cache_key(request(), identity(user_id="other-user"), settings()).key != base


def test_unknown_fields_force_bypass():
    result = build_exact_cache_key(request(experimental_sampling=True), identity(), settings())

    assert not result.cacheable
    assert result.reason_code == "unknown_output_affecting_field"
    assert result.key is None


def test_client_supplied_scope_metadata_forces_bypass():
    result = build_exact_cache_key(request(metadata={"tenant_id": "tenant-1"}), identity(), settings())

    assert not result.cacheable
    assert result.reason_code == "client_supplied_scope_metadata"


def test_unsupported_response_format_forces_bypass():
    result = build_exact_cache_key(request(response_format={"type": "audio"}), identity(), settings())

    assert not result.cacheable
    assert result.reason_code == "unsupported_response_format"


def test_key_and_schema_versions_change_namespace():
    base = build_exact_cache_key(request(), identity(), settings()).key
    key_v2 = build_exact_cache_key(request(), identity(), settings(key_version="v2")).key
    schema_v2 = build_exact_cache_key(request(), identity(), settings(schema_version="v2")).key

    assert ":v1:v1:" in base
    assert ":v1:v2:" in key_v2
    assert ":v2:v1:" in schema_v2
    assert key_v2 != base
    assert schema_v2 != base
