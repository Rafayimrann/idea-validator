"""Small key-value store for caches and per-run budget counters: Redis when REDIS_URL is set,
otherwise in-process (tests, local runs). A Redis outage never stops the tool layer."""

import logging
import time
from typing import Protocol

log = logging.getLogger("tools.store")


class KV(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def set(self, key: str, value: str, ttl_s: int) -> None: ...
    async def incr(self, key: str, amount: int, ttl_s: int) -> int: ...


class MemoryKV:
    def __init__(self) -> None:
        self._data: dict[str, tuple[float, str]] = {}

    async def get(self, key: str) -> str | None:
        hit = self._data.get(key)
        if hit is None or hit[0] < time.monotonic():
            return None
        return hit[1]

    async def set(self, key: str, value: str, ttl_s: int) -> None:
        self._data[key] = (time.monotonic() + ttl_s, value)

    async def incr(self, key: str, amount: int, ttl_s: int) -> int:
        cur = int(await self.get(key) or 0) + amount
        await self.set(key, str(cur), ttl_s)
        return cur


class RedisKV:
    def __init__(self, url: str) -> None:
        import redis.asyncio as redis

        self._r = redis.from_url(url, decode_responses=True)
        self._fallback = MemoryKV()

    async def get(self, key: str) -> str | None:
        try:
            v = await self._r.get(key)
            return v if isinstance(v, str) else None
        except Exception:
            log.warning("redis get failed; using in-process store")
            return await self._fallback.get(key)

    async def set(self, key: str, value: str, ttl_s: int) -> None:
        try:
            await self._r.set(key, value, ex=ttl_s)
        except Exception:
            log.warning("redis set failed; using in-process store")
            await self._fallback.set(key, value, ttl_s)

    async def incr(self, key: str, amount: int, ttl_s: int) -> int:
        try:
            v = int(await self._r.incrby(key, amount))
            await self._r.expire(key, ttl_s)
            return v
        except Exception:
            return await self._fallback.incr(key, amount, ttl_s)
