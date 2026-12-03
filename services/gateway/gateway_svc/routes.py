"""Route layer: HTTP only. Parses and validates input (contracts), calls a service, maps errors."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from contracts import (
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
)
from gateway_svc.orchestrator_client import OrchestratorClient
from gateway_svc.security import decode_token
from gateway_svc.services import AuthService, IdeaService, ProfileService, RunService, ValidationService
from ideadb.session import get_session

router = APIRouter(prefix="/api")
bearer = HTTPBearer(auto_error=False)
Session = Annotated[AsyncSession, Depends(get_session)]


async def current_user(creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> str:
    user_id = decode_token(creds.credentials) if creds else None
    if user_id is None:
        raise HTTPException(status_code=401, detail="not logged in", headers={"WWW-Authenticate": "Bearer"})
    return user_id


UserId = Annotated[str, Depends(current_user)]


def orchestrator(request: Request) -> OrchestratorClient:
    client: OrchestratorClient = request.app.state.orchestrator
    return client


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


@router.post("/validate", response_model=StartRunResponse, status_code=status.HTTP_202_ACCEPTED)
async def validate(
    body: ValidateRequest, user: UserId, s: Session, orch: Annotated[OrchestratorClient, Depends(orchestrator)]
) -> StartRunResponse:
    return await ValidationService(s, orch).start(user, body)


@router.get("/runs/{run_id}", response_model=Run)
async def get_run(run_id: str, user: UserId, s: Session) -> Run:
    return await RunService(s).get(user, run_id)


@router.get("/runs/{run_id}/events", response_model=list[RunEvent])
async def run_events(run_id: str, user: UserId, s: Session, after: Annotated[int, Query(ge=0)] = 0) -> list[RunEvent]:
    """Phase 1: the UI polls this. Phase 2 turns it into an SSE stream."""
    return await RunService(s).events(user, run_id, after)


@router.get("/ideas", response_model=list[IdeaSummary])
async def ideas(user: UserId, s: Session) -> list[IdeaSummary]:
    return await IdeaService(s).list(user)
