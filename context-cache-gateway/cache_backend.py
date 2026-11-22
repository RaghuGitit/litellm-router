from __future__ import annotations

from typing import Protocol


class CacheBackendError(Exception):
    """Backend failures that callers can safely treat as cache misses."""


class CacheBackend(Protocol):
    async def get(self, key: str) -> bytes | None:
        ...

    async def set(self, key: str, value: bytes, ttl_seconds: int) -> None:
        ...

    async def delete(self, key: str) -> None:
        ...

    async def health_check(self) -> bool:
        ...


class InMemoryCacheBackend:
    def __init__(self) -> None:
        self._values: dict[str, bytes] = {}

    async def get(self, key: str) -> bytes | None:
        return self._values.get(key)

    async def set(self, key: str, value: bytes, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            raise CacheBackendError("cache ttl must be positive")
        self._values[key] = value

    async def delete(self, key: str) -> None:
        self._values.pop(key, None)

    async def health_check(self) -> bool:
        return True
