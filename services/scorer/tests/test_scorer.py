"""M10 scorer: fine-tuned path, retry, hosted fallback, invented ids removed."""

import json
from typing import Any

import httpx
import pytest

from contracts import Dimension, LLMResponse, ModelScoreRequest
from scorer_svc import main as api
from scorer_svc.model import BadReply, LlamaClient, parse_reply

IDS = ["card_00000001#c0", "card_00000002#c0"]
REQ = ModelScoreRequest(
    run_id="run_t", dimension=Dimension.COMPETITION, rubric_ref="competition@v1", system="s", user="u", evidence_ids=IDS
)


def reply(**over: Any) -> str:
    body = {"score": 2.4, "confidence": 0.7, "evidence_ids": [IDS[0]], "reason": "Two close rivals."}
    return json.dumps(body | over)


def llama(replies: list[str | int]) -> tuple[LlamaClient, list[dict[str, Any]]]:
    """A llama.cpp server stand-in: each item is a reply text or an HTTP status to fail with."""
    seen: list[dict[str, Any]] = []
    queue = list(replies)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        seen.append(json.loads(request.content))
        item = queue.pop(0)
        if isinstance(item, int):
            return httpx.Response(item)
        usage = {"prompt_tokens": 100, "completion_tokens": 20}
        return httpx.Response(200, json={"choices": [{"message": {"content": item}}], "usage": usage})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return LlamaClient("http://llama", http), seen


class FakeTools:
    def __init__(self, text: str | Exception) -> None:
        self.text = text
        self.calls = 0

    async def llm(self, system: str, user: str, **kw: Any) -> LLMResponse:
        self.calls += 1
        if isinstance(self.text, Exception):
            raise self.text
        return LLMResponse(
            text=self.text, model="openai/gpt-oss-120b", tokens_in=300, tokens_out=40, cost_usd=0, latency_ms=5
        )

    async def aclose(self) -> None:
        pass


@pytest.fixture(autouse=True)
def state() -> Any:
    api.state.counts = {"finetuned": 0, "fallback": 0, "failed": 0}
    api.state.fallback = True
    yield api.state
    api.state.llama = None
    api.state.tools = None


def test_parse_reply_checks_and_rounds() -> None:
    r = parse_reply("```json\n" + reply(evidence_ids=[IDS[0], "card_made_up#c0"]) + "\n```", IDS)
    assert r.score == 2.5 and r.evidence_ids == [IDS[0]] and r.dropped_ids == ["card_made_up#c0"]
    for bad in ["no json here", reply(score=7), reply(score="high"), reply(reason=""), "[1,2]"]:
        with pytest.raises(BadReply):
            parse_reply(bad, IDS)


async def test_finetuned_answers() -> None:
    api.state.llama, seen = llama([reply()])
    api.state.tools = FakeTools(reply())
    r = await api.score(REQ)
    assert (r.model, r.fallback_used, r.attempts, r.score) == (api.MODEL_NAME, False, 1, 2.5)
    assert r.tokens_in == 100 and seen[0]["temperature"] == 0.0
    assert seen[0]["response_format"]["type"] == "json_object"
    assert api.state.tools.calls == 0


async def test_retries_once_then_succeeds() -> None:
    api.state.llama, _ = llama(["{not json", reply(score=4)])
    r = await api.score(REQ)
    assert (r.score, r.attempts, r.fallback_used) == (4.0, 2, False)


async def test_falls_back_to_hosted_after_two_failures() -> None:
    api.state.llama, _ = llama([500, reply(score=9)])
    api.state.tools = tools = FakeTools(reply(score=3))
    r = await api.score(REQ)
    assert r.fallback_used and r.attempts == 3 and r.score == 3.0
    assert r.model == "openai/gpt-oss-120b" and tools.calls == 1
    assert api.state.counts == {"finetuned": 0, "fallback": 1, "failed": 0}


async def test_no_model_and_no_fallback_is_503() -> None:
    from fastapi import HTTPException

    api.state.fallback = False
    with pytest.raises(HTTPException) as e:
        await api.score(REQ)
    assert e.value.status_code == 503


async def test_fallback_failure_is_503() -> None:
    from fastapi import HTTPException

    from svc_common.http import ServiceError

    api.state.tools = FakeTools(ServiceError("tools", 503, "no key"))
    with pytest.raises(HTTPException) as e:
        await api.score(REQ)
    assert e.value.status_code == 503 and api.state.counts["failed"] == 1
