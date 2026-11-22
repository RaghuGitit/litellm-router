from __future__ import annotations

from cache_backend import CacheBackend
from config import ExactCacheSettings
from redis_cache_backend import RedisCacheBackend


def build_cache_backend(settings: ExactCacheSettings) -> CacheBackend | None:
    backend = settings.backend.lower()
    if backend in {"", "disabled", "none", "off"}:
        return None
    if backend in {"redis", "valkey"}:
        return RedisCacheBackend(
            settings.redis_url,
            operation_timeout_seconds=settings.operation_timeout_seconds,
        )
    raise ValueError(f"Unsupported cache backend: {settings.backend}")
