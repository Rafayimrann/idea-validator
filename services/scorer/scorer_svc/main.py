"""M10 Scorer: the fine-tuned model behind POST /score (one dimension per call).

Flow for each request:
  1. ask the fine-tuned model (llama.cpp server at LLAMA_URL);
  2. if the reply is unusable or the call fails, ask it once more;
  3. if that also fails, ask the hosted model through M5 /llm with the same prompt, and say so
     in the reply (fallback_used=True). With FALLBACK=off the service answers 503 instead.

GET /model reports which model is loaded and how often the fallback was used.
"""

import logging
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from prometheus_client import Counter, Histogram

from contracts import ModelScoreRequest, ModelScoreResponse
from scorer_svc.model import REPLY_SCHEMA, BadReply, LlamaClient, Reply, parse_reply
from svc_common.app import create_app
from svc_common.http import ServiceError
from svc_common.tools_client import ToolsClient

log = logging.getLogger("scorer")

CALLS = Counter("scorer_calls_total", "Scoring calls by who answered", ["dimension", "answered_by"])
BAD = Counter("scorer_bad_replies_total", "Fine-tuned replies rejected", ["reason"])
DROPPED = Counter("scorer_dropped_evidence_ids_total", "Evidence ids the model invented and we removed")
LAT = Histogram("scorer_model_seconds", "Time spent in the model", ["backend"])

MODEL_NAME = os.environ.get("MODEL_NAME", "scorer-qwen2.5-1.5b-qlora@v1")
ATTEMPTS = int(os.environ.get("SCORER_ATTEMPTS", "2"))


class State:
    llama: LlamaClient | None = None
    tools: ToolsClient | None = None
    http: httpx.AsyncClient
    fallback: bool = True
    counts: dict[str, int]


state = State()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    state.http = httpx.AsyncClient(timeout=float(os.environ.get("LLAMA_TIMEOUT_S", "60")))
    llama_url = os.environ.get("LLAMA_URL", "")
    state.llama = LlamaClient(llama_url, state.http) if llama_url else None
    tools_url = os.environ.get("TOOLS_URL", "")
    state.tools = ToolsClient(tools_url, caller="scorer") if tools_url else None
    state.fallback = os.environ.get("FALLBACK", "on") != "off"
    state.counts = {"finetuned": 0, "fallback": 0, "failed": 0}
    yield
    await state.http.aclose()
    if state.tools is not None:
        await state.tools.aclose()


async def ready() -> bool:
    """Ready when either the fine-tuned model or the fallback can answer."""
    if state.llama is not None and await state.llama.ready():
        return True
    return state.fallback and state.tools is not None


app = create_app("scorer", lifespan=lifespan, ready_check=ready)


def _response(
    reply: Reply, model: str, fallback: bool, attempts: int, start: float, t_in: int, t_out: int
) -> ModelScoreResponse:
    return ModelScoreResponse(
        score=reply.score,
        confidence=reply.confidence,
        evidence_ids=reply.evidence_ids,
        reason=reply.reason,
        model=model,
        fallback_used=fallback,
        attempts=attempts,
        latency_ms=int((time.perf_counter() - start) * 1000),
        tokens_in=t_in,
        tokens_out=t_out,
    )


@app.post("/score", response_model=ModelScoreResponse)
async def score(req: ModelScoreRequest) -> ModelScoreResponse:
    start = time.perf_counter()
    attempts = 0
    t_in = t_out = 0
    last_error = "no fine-tuned model configured (LLAMA_URL is empty)"
    if state.llama is not None:
        for _ in range(ATTEMPTS):
            attempts += 1
            t0 = time.perf_counter()
            try:
                c = await state.llama.complete(req.system, req.user)
                t_in, t_out = t_in + c.tokens_in, t_out + c.tokens_out
                reply = parse_reply(c.text, req.evidence_ids)
            except BadReply as e:
                BAD.labels("bad_json" if "JSON" in str(e) else "bad_value").inc()
                last_error = f"bad reply: {e}"
                continue
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
                BAD.labels("unavailable").inc()
                last_error = f"model unavailable: {e}"
                continue
            finally:
                LAT.labels("finetuned").observe(time.perf_counter() - t0)
            DROPPED.inc(len(reply.dropped_ids))
            CALLS.labels(req.dimension.value, "finetuned").inc()
            state.counts["finetuned"] += 1
            return _response(reply, MODEL_NAME, False, attempts, start, t_in, t_out)
        log.warning("fine-tuned model failed %d times for %s: %s", attempts, req.dimension.value, last_error)

    if not state.fallback or state.tools is None:
        state.counts["failed"] += 1
        CALLS.labels(req.dimension.value, "none").inc()
        raise HTTPException(status_code=503, detail=last_error)

    attempts += 1
    t0 = time.perf_counter()
    try:
        r = await state.tools.llm(
            req.system,
            req.user,
            json_schema=REPLY_SCHEMA,
            max_tokens=400,
            run_id=req.run_id or None,
        )
        reply = parse_reply(r.text, req.evidence_ids)
    except (ServiceError, httpx.HTTPError, BadReply) as e:
        state.counts["failed"] += 1
        CALLS.labels(req.dimension.value, "none").inc()
        raise HTTPException(status_code=503, detail=f"{last_error}; fallback failed: {e}") from e
    finally:
        LAT.labels("hosted").observe(time.perf_counter() - t0)
    DROPPED.inc(len(reply.dropped_ids))
    CALLS.labels(req.dimension.value, "fallback").inc()
    state.counts["fallback"] += 1
    return _response(reply, r.model, True, attempts, start, t_in + r.tokens_in, t_out + r.tokens_out)


@app.get("/model")
async def model() -> dict[str, object]:
    loaded = state.llama is not None and await state.llama.ready()
    return {
        "model": MODEL_NAME,
        "loaded": loaded,
        "fallback": "hosted via M5 /llm" if state.fallback and state.tools else "off",
        "answered": state.counts,
    }
