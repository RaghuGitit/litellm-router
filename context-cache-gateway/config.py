from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class GatewaySettings:
    litellm_base_url: str
    host: str
    port: int
    http_timeout_seconds: float
    log_level: str

    @classmethod
    def from_env(cls) -> "GatewaySettings":
        return cls(
            litellm_base_url=os.getenv("LITELLM_INTERNAL_URL", "http://litellm:4000").rstrip("/"),
            host=os.getenv("GATEWAY_HOST", "0.0.0.0"),
            port=int(os.getenv("GATEWAY_PORT", "4100")),
            http_timeout_seconds=float(os.getenv("GATEWAY_HTTP_TIMEOUT_SECONDS", "30")),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
        )


settings = GatewaySettings.from_env()


@dataclass(frozen=True)
class ExactCacheSettings:
    backend: str
    redis_url: str
    namespace: str
    key_version: str
    schema_version: str
    default_ttl_seconds: int
    min_ttl_seconds: int
    max_ttl_seconds: int
    max_entry_bytes: int
    operation_timeout_seconds: float
    sensitive_markers: tuple[str, ...]

    @classmethod
    def from_env(cls) -> "ExactCacheSettings":
        return cls(
            backend=os.getenv("CACHE_BACKEND", "disabled"),
            redis_url=os.getenv("CACHE_REDIS_URL", "redis://context-cache-redis:6379/0"),
            namespace=os.getenv("CACHE_NAMESPACE", "litellm-router"),
            key_version=os.getenv("CACHE_KEY_VERSION", "v1"),
            schema_version=os.getenv("CACHE_SCHEMA_VERSION", "v1"),
            default_ttl_seconds=int(os.getenv("CACHE_DEFAULT_TTL_SECONDS", "300")),
            min_ttl_seconds=int(os.getenv("CACHE_MIN_TTL_SECONDS", "1")),
            max_ttl_seconds=int(os.getenv("CACHE_MAX_TTL_SECONDS", "86400")),
            max_entry_bytes=int(os.getenv("CACHE_MAX_ENTRY_BYTES", "1048576")),
            operation_timeout_seconds=float(os.getenv("CACHE_OPERATION_TIMEOUT_SECONDS", "1.0")),
            sensitive_markers=_csv_tuple(os.getenv("CACHE_SENSITIVE_MARKERS", "")),
        )


def _csv_tuple(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in value.split(",") if item.strip())
