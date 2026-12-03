import httpx
import pytest

from contracts import FetchRequest
from tools_svc.fetcher import Fetcher, MemoryCache, NotAllowedError, UpstreamError, host_allowed
from tools_svc.settings import Settings


def settings(**kw: object) -> Settings:
    base: dict[str, object] = dict(allowed_domains=["hn.algolia.com", "api.github.com"], min_interval_s=0.0)
    base.update(kw)
    return Settings(**base)  # type: ignore[arg-type]


def make(handler: object, **kw: object) -> tuple[Fetcher, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)  # type: ignore[operator]

    client = httpx.AsyncClient(transport=httpx.MockTransport(wrapped))
    return Fetcher(settings(**kw), MemoryCache(), client), seen


def test_host_allowed() -> None:
    assert host_allowed("hn.algolia.com", ["hn.algolia.com"])
    assert host_allowed("x.hn.algolia.com", ["hn.algolia.com"])
    assert not host_allowed("evilhn.algolia.com.attacker.io", ["hn.algolia.com"])
    assert not host_allowed("algolia.com", ["hn.algolia.com"])


async def test_blocks_hosts_outside_allow_list() -> None:
    f, seen = make(lambda r: httpx.Response(200, text="x"))
    with pytest.raises(NotAllowedError):
        await f.fetch(FetchRequest(url="https://example.com/"))
    assert seen == []


async def test_sends_user_agent_and_caches() -> None:
    f, seen = make(lambda r: httpx.Response(200, json={"ok": True}), user_agent="TestAgent/1")
    r1 = await f.fetch(FetchRequest(url="https://hn.algolia.com/api/v1/search", params={"query": "x"}))
    r2 = await f.fetch(FetchRequest(url="https://hn.algolia.com/api/v1/search", params={"query": "x"}))
    assert not r1.from_cache and r2.from_cache
    assert len(seen) == 1
    assert seen[0].headers["user-agent"] == "TestAgent/1"
    assert seen[0].url.params["query"] == "x"


async def test_github_token_only_sent_to_github() -> None:
    f, seen = make(lambda r: httpx.Response(200, json={}), github_token="secret-token")
    await f.fetch(FetchRequest(url="https://api.github.com/search/repositories"))
    await f.fetch(FetchRequest(url="https://hn.algolia.com/api/v1/search"))
    assert seen[0].headers["authorization"] == "Bearer secret-token"
    assert "authorization" not in seen[1].headers


async def test_retries_on_5xx_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr("tools_svc.fetcher.asyncio.sleep", no_sleep)
    answers = iter([httpx.Response(503), httpx.Response(200, text="fine")])
    f, seen = make(lambda r: next(answers))
    r = await f.fetch(FetchRequest(url="https://hn.algolia.com/x"))
    assert r.text == "fine" and len(seen) == 2


async def test_4xx_is_an_upstream_error() -> None:
    f, _ = make(lambda r: httpx.Response(404))
    with pytest.raises(UpstreamError):
        await f.fetch(FetchRequest(url="https://hn.algolia.com/x"))


def test_http_urls_rejected_by_contract() -> None:
    with pytest.raises(ValueError):
        FetchRequest(url="http://hn.algolia.com/")
