"""robots.txt checks, cached per host for a day (Guide §5)."""

import logging
import time
from collections.abc import Awaitable, Callable
from urllib.robotparser import RobotFileParser

log = logging.getLogger("tools.robots")

# fetch_robots(url) -> (status, text)
RobotsFetcher = Callable[[str], Awaitable[tuple[int, str]]]


class RobotsCache:
    def __init__(self, fetch: RobotsFetcher, user_agent: str, exempt: list[str], ttl_s: int = 86400) -> None:
        self.fetch = fetch
        self.user_agent = user_agent
        self.exempt = exempt
        self.ttl_s = ttl_s
        self._cache: dict[str, tuple[float, RobotFileParser]] = {}

    def is_exempt(self, host: str) -> bool:
        return any(host == d or host.endswith("." + d) for d in self.exempt)

    async def allowed(self, scheme: str, host: str, url: str) -> bool:
        if self.is_exempt(host):
            return True
        cached = self._cache.get(host)
        if cached is None or cached[0] < time.monotonic():
            parser = RobotFileParser()
            try:
                status, text = await self.fetch(f"{scheme}://{host}/robots.txt")
            except Exception:
                log.warning("robots.txt for %s unreachable; disallowing for now", host)
                status, text = 503, ""
            # Same rules as the standard library: 401/403 -> everything disallowed,
            # other 4xx -> no robots.txt -> everything allowed, 5xx -> disallowed.
            if status in (401, 403) or status >= 500:
                parser.parse(["User-agent: *", "Disallow: /"])
            elif status >= 400:
                parser.parse([])
            else:
                parser.parse(text.splitlines())
            cached = (time.monotonic() + self.ttl_s, parser)
            self._cache[host] = cached
        return cached[1].can_fetch(self.user_agent, url)
