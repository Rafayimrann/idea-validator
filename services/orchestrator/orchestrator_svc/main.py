"""M3 Orchestrator API. The gateway creates a run row and calls POST /runs; the run executes in
the background. On startup, unfinished runs are resumed from their last completed step."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException

from contracts import (
    ScoreRequest,
    ScoreResponse,
    SearchRequest,
    SearchResponse,
    StartRunRequest,
    TraceRecord,
    Verdict,
    VerdictRequest,
)
from ideadb.session import db_ready, dispose, session_factory
from orchestrator_svc.machine import ValidateMachine
from orchestrator_svc.store import PgRunStore, RunNotFoundError
from svc_common.app import create_app
from svc_common.http import post_model
from svc_common.tracing import read_trace

log = logging.getLogger("orchestrator")


class HttpDeps:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client
        self.kb = os.environ.get("KB_URL", "http://kb:8000")
        self.validators = os.environ.get("VALIDATORS_URL", "http://validators:8000")
        self.verdict_url = os.environ.get("VERDICT_URL", "http://verdict:8000")

    async def search(self, req: SearchRequest) -> SearchResponse:
        return await post_model(self.client, f"{self.kb}/search", req, SearchResponse, "kb")

    async def score(self, req: ScoreRequest) -> ScoreResponse:
        return await post_model(self.client, f"{self.validators}/score", req, ScoreResponse, "validators")

    async def verdict(self, req: VerdictRequest) -> Verdict:
        return await post_model(self.client, f"{self.verdict_url}/verdict", req, Verdict, "verdict")


class State:
    machine: ValidateMachine
    store: PgRunStore
    client: httpx.AsyncClient
    tasks: set[asyncio.Task[object]]


state = State()


def start(run_id: str) -> None:
    task: asyncio.Task[object] = asyncio.create_task(state.machine.run(run_id))  # type: ignore[arg-type]
    state.tasks.add(task)
    task.add_done_callback(state.tasks.discard)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    state.client = httpx.AsyncClient(timeout=170.0)
    state.store = PgRunStore(session_factory())
    state.machine = ValidateMachine(HttpDeps(state.client), state.store)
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


@app.post("/runs", status_code=202)
async def start_run(req: StartRunRequest) -> dict[str, str]:
    try:
        await state.store.load(req.run_id)
    except RunNotFoundError as e:
        raise HTTPException(status_code=404, detail="run not found") from e
    start(req.run_id)
    return {"run_id": req.run_id, "status": "accepted"}


@app.get("/runs/{run_id}/trace", response_model=list[TraceRecord])
async def trace(run_id: str) -> list[TraceRecord]:
    return read_trace(run_id)
