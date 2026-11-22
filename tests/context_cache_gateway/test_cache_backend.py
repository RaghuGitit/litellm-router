from __future__ import annotations

import asyncio

import pytest

from cache_backend import CacheBackendError, InMemoryCacheBackend
from redis_cache_backend import RedisCacheBackend


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, bytes] = {}
        self.fail_next = False

    async def get(self, key: str):
        self._maybe_fail()
        return self.values.get(key)

    async def set(self, key: str, value: bytes, ex: int):
        self._maybe_fail()
        self.values[key] = value
        return True

    async def delete(self, key: str):
        self._maybe_fail()
        self.values.pop(key, None)
        return 1

    async def ping(self):
        self._maybe_fail()
        return True

    def _maybe_fail(self) -> None:
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("redis unavailable")


class HangingRedis(FakeRedis):
    async def get(self, key: str):
        await asyncio.sleep(10)


@pytest.mark.anyio
async def test_in_memory_backend_contract():
    backend = InMemoryCacheBackend()

    await backend.set("key", b"value", 30)

    assert await backend.get("key") == b"value"
    assert await backend.health_check()
    await backend.delete("key")
    assert await backend.get("key") is None


@pytest.mark.anyio
async def test_redis_adapter_get_set_delete_and_health():
    fake = FakeRedis()
    backend = RedisCacheBackend("redis://cache:6379/0", client=fake, operation_timeout_seconds=1)

    await backend.set("key", b"value", 30)

    assert await backend.get("key") == b"value"
    assert await backend.health_check()
    await backend.delete("key")
    assert await backend.get("key") is None


@pytest.mark.anyio
async def test_redis_adapter_wraps_errors_as_cache_errors():
    fake = FakeRedis()
    fake.fail_next = True
    backend = RedisCacheBackend("redis://cache:6379/0", client=fake, operation_timeout_seconds=1)

    with pytest.raises(CacheBackendError):
        await backend.get("key")


@pytest.mark.anyio
async def test_redis_adapter_timeout_is_cache_error():
    backend = RedisCacheBackend("redis://cache:6379/0", client=HangingRedis(), operation_timeout_seconds=0.01)

    with pytest.raises(CacheBackendError):
        await backend.get("key")
