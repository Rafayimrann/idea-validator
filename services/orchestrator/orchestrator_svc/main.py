"""M3 Orchestrator API. The gateway creates a run row and calls POST /runs; the run executes in the
background. Student actions (answer, approve, challenge) go through here because the orchestrator owns
run state. On startup, unfinished runs are resumed from their last completed step."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from contracts import AnswerRequest, ApproveRequest, Dimension, StartRunRequest, TraceRecord
from ideadb.session import db_ready, dispose, session_factory
from orchestrator_svc import actions
from orchestrator_svc.cache import Cache, MemoryCache, RedisCache
from orchestrator_svc.config import Budgets
from orchestrator_svc.deps import HttpDeps
from orchestrator_svc.machine import Engine
from orchestrator_svc.store import PgRunStore, RunNotFoundError
from svc_common.app import create_app
from svc_common.tracing import read_trace

log = logging.getLogger("orchestrator")


class State:
    engine: Engine
    store: PgRunStore
    client: httpx.AsyncClient
    tasks: set[asyncio.Task[object]]


state = State()


def start(run_id: str) -> None:
    task: asyncio.Task[object] = asyncio.create_task(state.engine.run(run_id))  # type: ignore[arg-type]
    state.tasks.add(task)
    task.add_done_callback(state.tasks.discard)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    state.client = httpx.AsyncClient(timeout=170.0)
    state.store = PgRunStore(session_factory())
    redis_url = os.environ.get("REDIS_URL")
    cache: Cache = RedisCache(redis_url) if redis_url else MemoryCache()
    state.engine = Engine(HttpDeps(state.client), state.store, Budgets.load(), cache)
    state.tasks = set()
    try:
        for run_id in await state.store.unfinished():
            log.info("resuming run %s", run_id)
            start(run_id)
    except Exception:
        log.exception("could not resume unfinished runs")
    yield
    for t in state.tasks:
        t.cancel()
    await state.client.aclose()
    await dispose()


app = create_app("orchestrator", ready_check=db_ready, lifespan=lifespan)


async def _known(run_id: str) -> None:
    try:
        await state.store.load(run_id)
    except RunNotFoundError as e:
        raise HTTPException(status_code=404, detail="run not found") from e


@app.post("/runs", status_code=202)
async def start_run(req: StartRunRequest) -> dict[str, str]:
    await _known(req.run_id)
    start(req.run_id)
    return {"run_id": req.run_id, "status": "accepted"}


@app.post("/runs/{run_id}/answer", status_code=202)
async def answer(run_id: str, req: AnswerRequest) -> dict[str, str]:
    await _known(run_id)
    try:
        await actions.answer(state.engine, run_id, {a.question_id: a.value for a in req.answers})
    except actions.ActionError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    start(run_id)
    return {"run_id": run_id, "status": "resumed"}


@app.post("/runs/{run_id}/approve", status_code=202)
async def approve(run_id: str, req: ApproveRequest) -> dict[str, str]:
    await _known(run_id)
    try:
        await actions.approve(state.engine, run_id, req.approve)
    except actions.ActionError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    start(run_id)
    return {"run_id": run_id, "status": "resumed"}


class ChallengeBody(BaseModel):
    dimension: Dimension


@app.post("/runs/{run_id}/challenge")
async def challenge(run_id: str, body: ChallengeBody) -> dict[str, object]:
    await _known(run_id)
    try:
        return await actions.challenge_claim(state.engine, run_id, body.dimension)
    except actions.ActionError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@app.get("/runs/{run_id}/trace", response_model=list[TraceRecord])
async def trace(run_id: str) -> list[TraceRecord]:
    """From the trace service when there is one (every service's records), else local files."""
    url = os.environ.get("TRACE_URL")
    if url:
        try:
            r = await state.client.get(f"{url.rstrip('/')}/runs/{run_id}/trace", timeout=20.0)
            if r.status_code < 400:
                return [TraceRecord.model_validate(x) for x in r.json()]
            log.warning("trace service returned %d", r.status_code)
        except httpx.HTTPError as e:
            log.warning("trace service unreachable: %s", e)
    return read_trace(run_id)
