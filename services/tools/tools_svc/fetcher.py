"""The single controlled exit to the internet for data (M5 /fetch).

Every request passes, in order: allow-list -> robots.txt -> per-run page budget -> cache ->
per-domain token bucket -> request with back-off on 429/5xx -> sanitiser -> cache.
"""

import asyncio
import hashlib
import json
import logging
from datetime import UTC, datetime
from urllib.parse import urlencode, urlsplit

import httpx
from prometheus_client import Counter

from contracts import FetchRequest, FetchResponse
from svc_common.guardrails import sanitise_payload
from tools_svc.ratelimit import DomainLimiter
from tools_svc.robots import RobotsCache
from tools_svc.settings import Settings
from tools_svc.store import KV

log = logging.getLogger("tools.fetch")

FETCHES = Counter("tool_fetch_total", "Fetches by host and outcome", ["host", "outcome"])
INJECTIONS = Counter("tool_injections_removed_total", "Instruction-like passages stripped from fetched text", ["host"])


class NotAllowedError(Exception):
    pass


class BudgetExceededError(Exception):
    pass


class UpstreamError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def host_allowed(host: str, allowed: list[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in allowed)


class Fetcher:
    def __init__(self, settings: Settings, kv: KV, client: httpx.AsyncClient | None = None) -> None:
        self.s = settings
        self.kv = kv
        self.client = client or httpx.AsyncClient(timeout=settings.timeout_s, follow_redirects=False)
        self.limiter = DomainLimiter(settings.domain_rates, settings.default_rate, settings.burst)
        self.robots = RobotsCache(self._fetch_robots, settings.user_agent, settings.robots_exempt)
        self.sleep = asyncio.sleep

    async def _fetch_robots(self, url: str) -> tuple[int, str]:
        r = await self.client.get(url, headers={"User-Agent": self.s.user_agent})
        return r.status_code, r.text

    def _headers(self, host: str) -> dict[str, str]:
        h = {"User-Agent": self.s.user_agent, "Accept": "application/json, text/plain;q=0.9, */*;q=0.5"}
        if host == "api.github.com":
            h["Accept"] = "application/vnd.github+json"
            if self.s.github_token:
                h["Authorization"] = f"Bearer {self.s.github_token}"
        if host == "api.producthunt.com" and self.s.producthunt_token:
            h["Authorization"] = f"Bearer {self.s.producthunt_token}"
        return h

    async def _check_budget(self, req: FetchRequest) -> None:
        if req.run_id and req.budget_pages is not None:
            used = await self.kv.incr(f"budget:pages:{req.run_id}", 1, 86400)
            if used > req.budget_pages:
                raise BudgetExceededError(f"run {req.run_id} used its page budget ({req.budget_pages})")

    async def fetch(self, req: FetchRequest) -> FetchResponse:
        parts = urlsplit(req.url)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not host_allowed(host, self.s.allowed_domains):
            FETCHES.labels(host or "?", "blocked_allowlist").inc()
            raise NotAllowedError(f"host not on the allow-list: {host}")
        full_url = req.url + (
            ("&" if parts.query else "?") + urlencode(sorted(req.params.items())) if req.params else ""
        )
        if not await self.robots.allowed(parts.scheme, host, full_url):
            FETCHES.labels(host, "blocked_robots").inc()
            raise NotAllowedError(f"robots.txt of {host} disallows this path")

        body = json.dumps(req.json_body, sort_keys=True) if req.json_body is not None else ""
        key = "fetch:" + hashlib.sha256(f"{req.method} {full_url} {body}".encode()).hexdigest()
        cached = await self.kv.get(key)
        if cached is not None:
            FETCHES.labels(host, "cache_hit").inc()
            return FetchResponse(**json.loads(cached), from_cache=True)
        await self._check_budget(req)

        resp: httpx.Response | None = None
        for attempt in range(self.s.max_retries):
            await self.limiter.bucket(host).take()
            try:
                if req.method == "POST":
                    resp = await self.client.post(full_url, json=req.json_body, headers=self._headers(host))
                else:
                    resp = await self.client.get(full_url, headers=self._headers(host))
            except httpx.HTTPError as e:
                if attempt == self.s.max_retries - 1:
                    FETCHES.labels(host, "network_error").inc()
                    raise UpstreamError(502, f"network error: {e}") from e
                await self.sleep(2**attempt)
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                retry_after = resp.headers.get("retry-after", "")
                delay = float(retry_after) if retry_after.isdigit() else 2.0**attempt
                log.warning("upstream %s from %s, retry in %.1fs", resp.status_code, host, delay)
                if attempt < self.s.max_retries - 1:
                    await self.sleep(min(delay, 60))
                    continue
            break
        assert resp is not None
        if resp.status_code >= 400:
            FETCHES.labels(host, f"http_{resp.status_code}").inc()
            raise UpstreamError(resp.status_code, f"{host} answered {resp.status_code}")

        raw = resp.content[: self.s.max_bytes].decode(resp.encoding or "utf-8", errors="replace")
        content_type = resp.headers.get("content-type", "")
        text, removed = sanitise_payload(raw, content_type)
        if removed:
            INJECTIONS.labels(host).inc(removed)
            log.warning("sanitiser removed %d instruction-like passages from %s", removed, full_url)
        out = {
            "url": full_url,
            "status": resp.status_code,
            "content_type": content_type,
            "text": text,
            "fetched_at": datetime.now(UTC).isoformat(),
            "injections_removed": removed,
        }
        await self.kv.set(key, json.dumps(out), self.s.cache_ttl_s)
        FETCHES.labels(host, "ok").inc()
        return FetchResponse(**out, from_cache=False)  # type: ignore[arg-type]
