"""Token buckets: per-domain politeness for fetches and request/token limits for the model API."""

import asyncio
import time
from collections.abc import Callable


class TokenBucket:
    """Holds up to `capacity` tokens and refills `rate` tokens per second. `take(n)` waits until n
    tokens are available. `clock` and `sleep` are injectable so tests run instantly."""

    def __init__(
        self,
        rate: float,
        capacity: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], object] = asyncio.sleep,
    ) -> None:
        if rate <= 0 or capacity <= 0:
            raise ValueError("rate and capacity must be positive")
        self.rate = rate
        self.capacity = capacity
        self.tokens = capacity
        self.clock = clock
        self.sleep = sleep
        self.updated = clock()
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        now = self.clock()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
        self.updated = now

    def wait_time(self, n: float = 1.0) -> float:
        self._refill()
        if self.tokens >= n:
            return 0.0
        return (n - self.tokens) / self.rate

    async def take(self, n: float = 1.0) -> float:
        """Take n tokens, waiting if needed. Returns how long it waited. A request larger than the
        bucket is allowed once the bucket is full (otherwise it could never run)."""
        n = min(n, self.capacity)
        waited = 0.0
        async with self._lock:
            while True:
                w = self.wait_time(n)
                if w <= 0:
                    self.tokens -= n
                    return waited
                res = self.sleep(w)
                if asyncio.iscoroutine(res):
                    await res
                waited += w


class DomainLimiter:
    def __init__(self, rates: dict[str, float], default_rate: float, burst: int) -> None:
        self.rates = rates
        self.default_rate = default_rate
        self.burst = burst
        self.buckets: dict[str, TokenBucket] = {}

    def bucket(self, host: str) -> TokenBucket:
        if host not in self.buckets:
            rate = next((r for d, r in self.rates.items() if host == d or host.endswith("." + d)), self.default_rate)
            self.buckets[host] = TokenBucket(rate, float(self.burst))
        return self.buckets[host]
