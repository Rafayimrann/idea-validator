"""Route layer: HTTP only. Parses and validates input (contracts), calls a service, maps errors."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from contracts import (
    AnswerRequest,
    ApproveRequest,
    ChallengeClaimRequest,
    CompareResponse,
    DiscoverRequest,
    IdeaDetail,
    IdeaSummary,
    LoginRequest,
    Profile,
    ProfileIn,
    RegisterRequest,
    Run,
    RunEvent,
    StartRunResponse,
    TokenResponse,
    ValidateRequest,
    WhatIfApplyRequest,
)
from gateway_svc.orchestrator_client import OrchestratorClient
from gateway_svc.security import decode_token
from gateway_svc.services import (
    AuthService,
    DiscoverService,
    IdeaService,
    ProfileService,
    RunService,
    ValidationService,
)
from ideadb.session import get_session, session_factory

router = APIRouter(prefix="/api")
bearer = HTTPBearer(auto_error=False)
Session = Annotated[AsyncSession, Depends(get_session)]
TERMINAL = {"SUCCEEDED", "FAILED"}
SSE_POLL_S = 0.5
SSE_MAX_S = 900


async def current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    access_token: Annotated[str | None, Query(include_in_schema=False)] = None,
) -> str:
    """Bearer token, or ?access_token= for the SSE stream (EventSource cannot send headers)."""
    token = creds.credentials if creds else access_token
    user_id = decode_token(token) if token else None
    if user_id is None:
        raise HTTPException(status_code=401, detail="not logged in", headers={"WWW-Authenticate": "Bearer"})
    return user_id


UserId = Annotated[str, Depends(current_user)]


def orchestrator(request: Request) -> OrchestratorClient:
    client: OrchestratorClient = request.app.state.orchestrator
    return client


Orch = Annotated[OrchestratorClient, Depends(orchestrator)]


# ------------------------------------------------------------------ U1: accounts and profile


@router.post("/auth/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, s: Session) -> TokenResponse:
    return await AuthService(s).register(body.email, body.password)


@router.post("/auth/login", response_model=TokenResponse)
async def login(body: LoginRequest, s: Session) -> TokenResponse:
    return await AuthService(s).login(body.email, body.password)


@router.get("/profile", response_model=Profile)
async def get_profile(user: UserId, s: Session) -> Profile:
    return await ProfileService(s).get(user)


@router.put("/profile", response_model=Profile)
async def put_profile(body: ProfileIn, user: UserId, s: Session) -> Profile:
    return await ProfileService(s).put(user, body)


# ------------------------------------------------------------------ U2, U5: start runs


@router.post("/validate", response_model=StartRunResponse, status_code=status.HTTP_202_ACCEPTED)
async def validate(body: ValidateRequest, user: UserId, s: Session, orch: Orch) -> StartRunResponse:
    return await ValidationService(s, orch).start(user, body)


@router.post("/discover", response_model=StartRunResponse, status_code=status.HTTP_202_ACCEPTED)
async def discover(body: DiscoverRequest, user: UserId, s: Session, orch: Orch) -> StartRunResponse:
    return await DiscoverService(s, orch).start(user, body)


# ------------------------------------------------------------------ U3, U4, U5: runs, live events, answers, approvals


@router.get("/runs/{run_id}", response_model=Run)
async def get_run(run_id: str, user: UserId, s: Session) -> Run:
    return await RunService(s).get(user, run_id)


async def _event_stream(run_id: str, user: str, last_seq: int) -> AsyncIterator[str]:
    """Server-Sent Events read from the database, so any gateway replica can serve any run."""
    waited = 0.0
    idle_polls = 0
    yield "retry: 2000\n\n"
    while waited < SSE_MAX_S:
        async with session_factory()() as s:
            svc = RunService(s)
            events = await svc.events(user, run_id, last_seq)
            run = await svc.owned(user, run_id)
        for e in events:
            last_seq = e.seq
            yield f"id: {e.seq}\nevent: {e.type}\ndata: {e.model_dump_json()}\n\n"
        idle_polls = 0 if events else idle_polls + 1
        if run.status in TERMINAL and idle_polls >= 2:
            yield f"event: end\ndata: {json.dumps({'status': run.status})}\n\n"
            return
        if idle_polls and idle_polls % 30 == 0:
            yield ": keep-alive\n\n"
        await asyncio.sleep(SSE_POLL_S)
        waited += SSE_POLL_S


@router.get("/runs/{run_id}/events", response_model=list[RunEvent])
async def run_events(
    run_id: str,
    user: UserId,
    s: Session,
    request: Request,
    after: Annotated[int, Query(ge=0)] = 0,
    last_event_id: Annotated[str | None, Header()] = None,
) -> Any:
    """`Accept: text/event-stream` (or ?stream=1): live SSE stream. Otherwise: a JSON list."""
    wants_stream = "text/event-stream" in request.headers.get("accept", "") or request.query_params.get("stream") == "1"
    if not wants_stream:
        return await RunService(s).events(user, run_id, after)
    await RunService(s).owned(user, run_id)  # 404 before the stream starts
    start = int(last_event_id) if last_event_id and last_event_id.isdigit() else after
    return StreamingResponse(
        _event_stream(run_id, user, start),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/runs/{run_id}/answer", status_code=status.HTTP_202_ACCEPTED)
async def answer(run_id: str, body: AnswerRequest, user: UserId, s: Session, orch: Orch) -> dict[str, Any]:
    await RunService(s).owned(user, run_id)
    return await orch.answer(run_id, [a.model_dump() for a in body.answers])


@router.post("/runs/{run_id}/approve", status_code=status.HTTP_202_ACCEPTED)
async def approve(run_id: str, body: ApproveRequest, user: UserId, s: Session, orch: Orch) -> dict[str, Any]:
    await RunService(s).owned(user, run_id)
    return await orch.approve(run_id, body.approve)


@router.get("/runs/{run_id}/trace")
async def run_trace(run_id: str, user: UserId, s: Session, orch: Orch) -> list[dict[str, Any]]:
    await RunService(s).owned(user, run_id)
    return await orch.trace(run_id)


# ------------------------------------------------------------------ U7, U8, U9: what-if, challenge, history, compare


@router.get("/ideas", response_model=list[IdeaSummary])
async def ideas(user: UserId, s: Session) -> list[IdeaSummary]:
    return await IdeaService(s).list(user)


@router.get("/ideas/{idea_id}/versions", response_model=IdeaDetail)
async def versions(idea_id: str, user: UserId, s: Session) -> IdeaDetail:
    return await IdeaService(s).detail(user, idea_id)


@router.post("/ideas/{idea_id}/whatif", response_model=StartRunResponse, status_code=status.HTTP_202_ACCEPTED)
async def whatif(idea_id: str, body: WhatIfApplyRequest, user: UserId, s: Session, orch: Orch) -> StartRunResponse:
    return await ValidationService(s, orch).apply_whatif(user, idea_id, body)


@router.post("/ideas/{idea_id}/challenge")
async def challenge(idea_id: str, body: ChallengeClaimRequest, user: UserId, s: Session, orch: Orch) -> dict[str, Any]:
    return await IdeaService(s).challenge(user, idea_id, body, orch)


@router.get("/compare", response_model=CompareResponse)
async def compare(a: str, b: str, user: UserId, s: Session) -> CompareResponse:
    return await IdeaService(s).compare(user, a, b)
