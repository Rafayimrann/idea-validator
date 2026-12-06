"""M9 Validation agents API: POST /score."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from contracts import Question, QuestionsRequest, ScoreRequest, ScoreResponse
from svc_common.app import create_app
from svc_common.tools_client import ToolsClient
from validators_svc.questions import questions_for
from validators_svc.rubrics import RubricSet
from validators_svc.scorers import Validators


class State:
    validators: Validators


state = State()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    backend = os.environ.get("SCORER_BACKEND", "auto")  # auto | llm | heuristic | finetuned
    tools = (
        None
        if backend == "heuristic"
        else ToolsClient(os.environ.get("TOOLS_URL", "http://tools:8000"), caller="validators")
    )
    state.validators = Validators(RubricSet.load(), tools, backend)
    yield
    if tools is not None:
        await tools.aclose()


app = create_app("validators", lifespan=lifespan)


@app.post("/score", response_model=ScoreResponse)
async def score(req: ScoreRequest) -> ScoreResponse:
    return await state.validators.score(req)


@app.get("/rubrics")
async def rubrics() -> dict[str, object]:
    rs = state.validators.rubrics
    return {
        "set_version": rs.set_version,
        "prompts_version": state.validators.reg.set_version,
        "backend": state.validators.backend,
        "rubrics": {d.value: r.ref for d, r in rs.rubrics.items()},
        "scorers": {k: [d.value for d in v] for k, v in rs.scorers.items()},
    }


@app.post("/questions", response_model=list[Question])
async def questions(req: QuestionsRequest) -> list[Question]:
    return questions_for(req.idea, req.profile)
