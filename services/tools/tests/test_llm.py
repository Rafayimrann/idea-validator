"""Groq connector tests with a mocked HTTP transport (no key, no network, no cost)."""

import json

import httpx
import pytest

from contracts import LLMMessage, LLMRequest
from tools_svc import llm as llm_mod
from tools_svc.llm import GroqClient, LLMBudgetError, LLMService, LLMUnavailableError, ScriptedClient
from tools_svc.settings import Settings
from tools_svc.store import MemoryKV


def settings(**kw: object) -> Settings:
    base: dict[str, object] = dict(groq_api_key="test-key", llm_rpm=6000, llm_tpm=10_000_000)
    base.update(kw)
    return Settings(**base)  # type: ignore[arg-type]


def req(**kw: object) -> LLMRequest:
    base: dict[str, object] = dict(system="You score ideas.", messages=[LLMMessage(role="user", content="IDEA: x")])
    base.update(kw)
    return LLMRequest(**base)  # type: ignore[arg-type]


def ok_body(text: str = '{"score": 3}') -> dict[str, object]:
    return {
        "id": "chatcmpl-1",
        "model": "openai/gpt-oss-120b",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 30},
    }


def groq(handler: object, **kw: object) -> tuple[GroqClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def wrapped(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return handler(r)  # type: ignore[operator]

    return GroqClient(settings(**kw), httpx.AsyncClient(transport=httpx.MockTransport(wrapped))), seen


@pytest.fixture(autouse=True)
def fast_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def nothing(_: float) -> None:
        return None

    monkeypatch.setattr(llm_mod, "_sleep", nothing)


async def test_request_shape_and_response_parsing() -> None:
    c, seen = groq(lambda r: httpx.Response(200, json=ok_body()))
    resp = await c.complete(req(json_schema={"type": "object"}))
    sent = json.loads(seen[0].content)
    assert seen[0].url.path == "/openai/v1/chat/completions"
    assert seen[0].headers["authorization"] == "Bearer test-key"
    assert sent["model"] == "openai/gpt-oss-120b"
    assert sent["reasoning_effort"] == "low"
    assert sent["response_format"] == {"type": "json_object"}
    assert sent["messages"][0]["role"] == "system" and "JSON Schema" in sent["messages"][0]["content"]
    assert sent["temperature"] == 0.0
    assert resp.text == '{"score": 3}' and resp.tokens_in == 120 and resp.tokens_out == 30
    assert resp.provider == "groq" and resp.cost_usd == 0.0  # free tier


async def test_cost_uses_configured_prices() -> None:
    c, _ = groq(lambda r: httpx.Response(200, json=ok_body()), llm_price_in=1.0, llm_price_out=2.0)
    resp = await c.complete(req())
    assert resp.cost_usd == pytest.approx(120 / 1e6 + 60 / 1e6)


async def test_no_json_mode_without_schema_and_model_override() -> None:
    c, seen = groq(lambda r: httpx.Response(200, json=ok_body("hi")))
    await c.complete(req(model="openai/gpt-oss-20b"))
    sent = json.loads(seen[0].content)
    assert "response_format" not in sent and sent["model"] == "openai/gpt-oss-20b"


async def test_reasoning_effort_is_left_out_when_empty() -> None:
    """A non-reasoning model rejects reasoning_effort, so an empty setting must not send it."""
    c, seen = groq(lambda r: httpx.Response(200, json=ok_body()), llm_reasoning_effort="")
    await c.complete(req())
    assert "reasoning_effort" not in json.loads(seen[0].content)


async def test_retries_on_rate_limit_then_succeeds() -> None:
    answers = iter([httpx.Response(429, headers={"retry-after": "1"}), httpx.Response(200, json=ok_body())])
    c, seen = groq(lambda r: next(answers))
    resp = await c.complete(req())
    assert len(seen) == 2 and resp.text


async def test_gives_up_on_persistent_rate_limit() -> None:
    c, _ = groq(lambda r: httpx.Response(429, headers={"retry-after": "1"}))
    with pytest.raises(LLMUnavailableError):
        await c.complete(req())


async def test_missing_key_disables_client() -> None:
    with pytest.raises(LLMUnavailableError):
        GroqClient(settings(groq_api_key=None))


async def test_service_caches_identical_requests() -> None:
    client = ScriptedClient(['{"a": 1}', '{"a": 2}'])
    svc = LLMService(client, MemoryKV(), settings())
    r1 = await svc.complete(req())
    r2 = await svc.complete(req())
    assert not r1.cache_hit and r2.cache_hit and r2.text == r1.text
    assert len(client.requests) == 1
    r3 = await svc.complete(req(system="different"))
    assert r3.text == '{"a": 2}'


async def test_service_enforces_token_budget_per_run() -> None:
    svc = LLMService(ScriptedClient(["a", "b", "c"]), MemoryKV(), settings())
    small = dict(run_id="run_1", budget_tokens=2200, max_tokens=1000)
    await svc.complete(req(**small))  # estimate ~1004, actual 15 tokens recorded
    await svc.complete(req(system="second", **small))
    with pytest.raises(LLMBudgetError):
        await svc.complete(req(system="third", **dict(small, budget_tokens=1000)))
