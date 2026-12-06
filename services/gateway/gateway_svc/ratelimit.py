"""Per-user rate limiting (M1 must-have). Fixed one-minute windows, counted in Redis when REDIS_URL
is set (shared by every gateway replica) or in-process otherwise."""

import logging
import os
import time
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import Counter

from gateway_svc.security import decode_token

log = logging.getLogger("gateway.ratelimit")
LIMITED = Counter("gateway_rate_limited_total", "Requests refused by the rate limiter", ["bucket"])

DEFAULT_PER_MIN = int(os.environ.get("RATE_LIMIT_PER_MIN", "120"))
RUNS_PER_MIN = int(os.environ.get("RATE_LIMIT_RUNS_PER_MIN", "10"))  # new validate/discover runs
EXPENSIVE = ("/api/validate", "/api/discover")


class Counters:
    def __init__(self) -> None:
        self.redis = None
        url = os.environ.get("REDIS_URL")
        if url:
            import redis.asyncio as redis

            self.redis = redis.from_url(url, decode_responses=True)
        self.mem: dict[str, int] = {}

    async def hit(self, key: str) -> int:
        if self.redis is not None:
            try:
                n = int(await self.redis.incr(key))
                if n == 1:
                    await self.redis.expire(key, 61)
                return n
            except Exception:
                log.warning("redis unavailable for rate limiting; using in-process counters")
        if len(self.mem) > 50_000:
            self.mem.clear()
        self.mem[key] = self.mem.get(key, 0) + 1
        return self.mem[key]


def who(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    token = auth.removeprefix("Bearer ").strip() or request.query_params.get("access_token", "")
    user = decode_token(token) if token else None
    return f"user:{user}" if user else f"ip:{request.client.host if request.client else 'unknown'}"


def middleware(
    counters: Counters,
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    async def limit(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        path = request.url.path
        if not path.startswith("/api/") or path.endswith("/events"):
            return await call_next(request)  # probes, metrics and live streams are not limited
        window = int(time.time() // 60)
        bucket = "runs" if (request.method == "POST" and path in EXPENSIVE) else "default"
        limit_n = RUNS_PER_MIN if bucket == "runs" else DEFAULT_PER_MIN
        n = await counters.hit(f"rl:{bucket}:{who(request)}:{window}")
        if n > limit_n:
            LIMITED.labels(bucket).inc()
            retry = 60 - int(time.time() % 60)
            return JSONResponse(
                {"detail": f"rate limit: {limit_n} requests per minute"},
                status_code=429,
                headers={"Retry-After": str(retry)},
            )
        return await call_next(request)

    return limit
