"""The single controlled exit to the internet for data (M5 /fetch).

Phase 1: domain allow-list, a clear User-Agent, a polite per-domain minimum interval, a cache
(Redis if REDIS_URL is set, else in-process) and a retry with back-off on 429/5xx.
Phase 2 adds token buckets, robots.txt and the sanitiser.
"""

import asyncio
import hashlib
import json
import logging
import time
from datetime import UTC, datetime
from typing import Protocol
from urllib.parse import urlencode, urlsplit

import httpx

from contracts import FetchRequest, FetchResponse
from tools_svc.settings import Settings

log = logging.getLogger("tools.fetch")


class NotAllowedError(Exception):
    pass


class UpstreamError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class Cache(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def set(self, key: str, value: str, ttl_s: int) -> None: ...


class MemoryCache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[float, str]] = {}

    async def get(self, key: str) -> str | None:
        hit = self._data.get(key)
        if hit is None or hit[0] < time.monotonic():
            return None
        return hit[1]

    async def set(self, key: str, value: str, ttl_s: int) -> None:
        self._data[key] = (time.monotonic() + ttl_s, value)


class RedisCache:
    def __init__(self, url: str) -> None:
        import redis.asyncio as redis

        self._r = redis.from_url(url, decode_responses=True)

    async def get(self, key: str) -> str | None:
        try:
            v = await self._r.get(key)
            return v if isinstance(v, str) else None
        except Exception:
            log.warning("redis get failed; continuing without cache")
            return None

    async def set(self, key: str, value: str, ttl_s: int) -> None:
        try:
            await self._r.set(key, value, ex=ttl_s)
        except Exception:
            log.warning("redis set failed; continuing without cache")


def host_allowed(host: str, allowed: list[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in allowed)


class Fetcher:
    def __init__(self, settings: Settings, cache: Cache, client: httpx.AsyncClient | None = None) -> None:
        self.s = settings
        self.cache = cache
        self.client = client or httpx.AsyncClient(timeout=settings.timeout_s, follow_redirects=False)
        self._locks: dict[str, asyncio.Lock] = {}
        self._last: dict[str, float] = {}

    async def _polite_wait(self, host: str) -> None:
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            wait = self._last.get(host, 0.0) + self.s.min_interval_s - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last[host] = time.monotonic()

    def _headers(self, host: str) -> dict[str, str]:
        h = {"User-Agent": self.s.user_agent, "Accept": "application/json, text/plain;q=0.9, */*;q=0.5"}
        if host == "api.github.com":
            h["Accept"] = "application/vnd.github+json"
            if self.s.github_token:
                h["Authorization"] = f"Bearer {self.s.github_token}"
        return h

    async def fetch(self, req: FetchRequest) -> FetchResponse:
        parts = urlsplit(req.url)
        host = parts.hostname or ""
        if parts.scheme != "https" or not host_allowed(host, self.s.allowed_domains):
            raise NotAllowedError(f"host not on the allow-list: {host}")
        full_url = req.url + (
            ("&" if parts.query else "?") + urlencode(sorted(req.params.items())) if req.params else ""
        )
        key = "fetch:" + hashlib.sha256(full_url.encode()).hexdigest()

        cached = await self.cache.get(key)
        if cached is not None:
            data = json.loads(cached)
            return FetchResponse(**data, from_cache=True)

        resp: httpx.Response | None = None
        for attempt in range(3):
            await self._polite_wait(host)
            try:
                resp = await self.client.get(full_url, headers=self._headers(host))
            except httpx.HTTPError as e:
                if attempt == 2:
                    raise UpstreamError(502, f"network error: {e}") from e
                await asyncio.sleep(2**attempt)
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                retry_after = resp.headers.get("retry-after", "")
                delay = float(retry_after) if retry_after.isdigit() else 2.0**attempt
                log.warning("upstream %s from %s, retry in %.1fs", resp.status_code, host, delay)
                if attempt < 2:
                    await asyncio.sleep(min(delay, 30))
                    continue
            break
        assert resp is not None
        if resp.status_code >= 400:
            raise UpstreamError(resp.status_code, f"{host} answered {resp.status_code}")

        text = resp.content[: self.s.max_bytes].decode(resp.encoding or "utf-8", errors="replace")
        out = {
            "url": full_url,
            "status": resp.status_code,
            "content_type": resp.headers.get("content-type", ""),
            "text": text,
            "fetched_at": datetime.now(UTC).isoformat(),
        }
        await self.cache.set(key, json.dumps(out), self.s.cache_ttl_s)
        return FetchResponse(**out, from_cache=False)  # type: ignore[arg-type]
