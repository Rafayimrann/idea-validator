"""M8 Idea Generator agents API: POST /ideate, /gap-analysis, /skeptic."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from contracts import GapAnalysisRequest, IdeaProposal, IdeateRequest, IdeateResponse, SkepticRequest, SkepticResponse
from ideation_svc.agents import analyse_gaps, ideate, object_to
from svc_common.app import create_app
from svc_common.tools_client import ToolsClient


class State:
    tools: ToolsClient | None


state = State()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    url = os.environ.get("TOOLS_URL")
    state.tools = ToolsClient(url, caller="ideation") if url else None
    yield
    if state.tools is not None:
        await state.tools.aclose()


app = create_app("ideation", lifespan=lifespan)


@app.post("/ideate", response_model=IdeateResponse)
async def ideate_route(req: IdeateRequest) -> IdeateResponse:
    return await ideate(req, state.tools)


@app.post("/gap-analysis", response_model=IdeaProposal)
async def gap_route(req: GapAnalysisRequest) -> IdeaProposal:
    return await analyse_gaps(req, state.tools)


@app.post("/skeptic", response_model=SkepticResponse)
async def skeptic_route(req: SkepticRequest) -> SkepticResponse:
    return await object_to(req, state.tools)
