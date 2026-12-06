"""Verdict cache and step cache (M2). Redis when REDIS_URL is set, else in-process.

Keys hash every input that can change the result, including the profile version, rubric set,
prompt set, engine version and model, so a rule change never serves a stale verdict (Guide §12).
"""

import hashlib
import json
import logging
import time
from typing import Any, Protocol

log = logging.getLogger("orchestrator.cache")


class Cache(Protocol):
    async def get(self, key: str) -> Any | None: ...
    async def set(self, key: str, value: Any, ttl_s: int) -> None: ...


def key(kind: str, inputs: Any) -> str:
    return f"{kind}:" + hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()


class MemoryCache:
    def __init__(self) -> None:
        self.data: dict[str, tuple[float, Any]] = {}

    async def get(self, k: str) -> Any | None:
        hit = self.data.get(k)
        return None if hit is None or hit[0] < time.monotonic() else hit[1]

    async def set(self, k: str, value: Any, ttl_s: int) -> None:
        self.data[k] = (time.monotonic() + ttl_s, value)


class RedisCache:
    def __init__(self, url: str) -> None:
        import redis.asyncio as redis

        self.r = redis.from_url(url, decode_responses=True)

    async def get(self, k: str) -> Any | None:
        try:
            v = await self.r.get(k)
        except Exception:
            log.warning("redis get failed")
            return None
        return json.loads(v) if isinstance(v, str) else None

    async def set(self, k: str, value: Any, ttl_s: int) -> None:
        try:
            await self.r.set(k, json.dumps(value, default=str), ex=ttl_s)
        except Exception:
            log.warning("redis set failed")
