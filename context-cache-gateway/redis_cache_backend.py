from __future__ import annotations

import asyncio
from typing import Any, Awaitable

from cache_backend import CacheBackendError


class RedisCacheBackend:
    def __init__(
        self,
        redis_url: str,
        *,
        client: Any | None = None,
        operation_timeout_seconds: float = 1.0,
    ) -> None:
        self._operation_timeout_seconds = operation_timeout_seconds
        self._client = client
        if self._client is None:
            self._client = _redis_client(redis_url, operation_timeout_seconds)

    async def get(self, key: str) -> bytes | None:
        value = await self._run(self._client.get(key), "get")
        if value is None:
            return None
        if isinstance(value, bytes):
            return value
        if isinstance(value, str):
            return value.encode("utf-8")
        raise CacheBackendError("cache backend returned an invalid value")

    async def set(self, key: str, value: bytes, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            raise CacheBackendError("cache ttl must be positive")
        await self._run(self._client.set(key, value, ex=ttl_seconds), "set")

    async def delete(self, key: str) -> None:
        await self._run(self._client.delete(key), "delete")

    async def health_check(self) -> bool:
        try:
            return bool(await self._run(self._client.ping(), "health_check"))
        except CacheBackendError:
            return False

    async def _run(self, awaitable: Awaitable[Any], operation: str) -> Any:
        try:
            return await asyncio.wait_for(awaitable, timeout=self._operation_timeout_seconds)
        except Exception as exc:
            if isinstance(exc, CacheBackendError):
                raise
            raise CacheBackendError(f"cache backend {operation} failed") from exc


def _redis_client(redis_url: str, timeout_seconds: float) -> Any:
    try:
        import redis.asyncio as redis
    except ImportError as exc:
        raise CacheBackendError("redis package is required for redis cache backend") from exc

    return redis.from_url(
        redis_url,
        decode_responses=False,
        socket_connect_timeout=timeout_seconds,
        socket_timeout=timeout_seconds,
    )
