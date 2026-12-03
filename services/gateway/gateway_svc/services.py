"""Service layer: business rules. Knows nothing about HTTP; raises DomainError subclasses."""

import logging

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from contracts import (
    EvidenceItem,
    IdeaSource,
    IdeaSummary,
    Profile,
    ProfileIn,
    Run,
    RunEvent,
    RunKind,
    RunStatus,
    StartRunResponse,
    TokenResponse,
    ValidateRequest,
    Verdict,
)
from gateway_svc.errors import ConflictError, NotFoundError, UnauthorizedError
from gateway_svc.orchestrator_client import OrchestratorClient
from gateway_svc.repositories import IdeaRepo, ProfileRepo, RunRepo, UserRepo
from gateway_svc.security import create_token, hash_password, token_ttl_s, verify_password
from ideadb.models import ProfileRow, RunRow

log = logging.getLogger("gateway")


class AuthService:
    def __init__(self, s: AsyncSession) -> None:
        self.s = s
        self.users = UserRepo(s)

    async def register(self, email: str, password: str) -> TokenResponse:
        if await self.users.by_email(email) is not None:
            raise ConflictError("an account with this email already exists")
        try:
            user = await self.users.add(email, hash_password(password))
            await self.s.commit()
        except IntegrityError as e:  # two registrations racing
            await self.s.rollback()
            raise ConflictError("an account with this email already exists") from e
        return TokenResponse(access_token=create_token(user.id), expires_in=token_ttl_s())

    async def login(self, email: str, password: str) -> TokenResponse:
        user = await self.users.by_email(email)
        if user is None or not verify_password(password, user.password_hash):
            raise UnauthorizedError("wrong email or password")
        return TokenResponse(access_token=create_token(user.id), expires_in=token_ttl_s())


def profile_from_row(row: ProfileRow) -> Profile:
    return Profile(
        user_id=row.user_id,
        version=row.version,
        skills=row.skills,
        hours_per_week=row.hours_per_week,
        weeks_available=row.weeks_available,
        team_size=row.team_size,
        compute=row.compute,  # type: ignore[arg-type]
        goal=row.goal,  # type: ignore[arg-type]
        interests=row.interests,
    )


class ProfileService:
    def __init__(self, s: AsyncSession) -> None:
        self.s = s
        self.repo = ProfileRepo(s)

    async def get(self, user_id: str) -> Profile:
        row = await self.repo.get(user_id)
        if row is None:
            raise NotFoundError("no profile yet")
        return profile_from_row(row)

    async def put(self, user_id: str, data: ProfileIn) -> Profile:
        row = await self.repo.upsert(user_id, data.model_dump(mode="json"))
        await self.s.commit()
        return profile_from_row(row)


class ValidationService:
    def __init__(self, s: AsyncSession, orchestrator: OrchestratorClient) -> None:
        self.s = s
        self.orchestrator = orchestrator

    async def start(self, user_id: str, req: ValidateRequest) -> StartRunResponse:
        profile = await ProfileService(self.s).get(user_id)  # NotFound -> the UI asks for a profile first
        ideas = IdeaRepo(self.s)
        idea = await ideas.add(user_id, req.title, IdeaSource.OWN.value)
        version = await ideas.add_version(idea.id, 1, req.title, req.text, profile.version)
        run = await RunRepo(self.s).add(
            RunRow(
                kind=RunKind.VALIDATE.value,
                user_id=user_id,
                idea_id=idea.id,
                idea_version_id=version.id,
                status=RunStatus.QUEUED.value,
                # The inputs are frozen into the run so it can be re-run or replayed exactly.
                state={
                    "input": {
                        "idea": {"idea_id": idea.id, "version": 1, "title": req.title, "text": req.text},
                        "profile": profile.model_dump(mode="json"),
                    }
                },
            )
        )
        await self.s.commit()
        await self.orchestrator.start(run.id)  # failure is logged; the orchestrator resumes QUEUED runs
        return StartRunResponse(run_id=run.id, idea_id=idea.id, version=1)


class RunService:
    def __init__(self, s: AsyncSession) -> None:
        self.repo = RunRepo(s)

    async def get(self, user_id: str, run_id: str) -> Run:
        row = await self.repo.get_for_user(run_id, user_id)
        if row is None:
            raise NotFoundError("run not found")
        vrow = await self.repo.verdict(run_id)
        return Run(
            run_id=row.id,
            kind=row.kind,  # type: ignore[arg-type]
            status=row.status,  # type: ignore[arg-type]
            current_step=row.current_step,
            idea_id=row.idea_id,
            version=await self.repo.version_number(row.idea_version_id),
            error=row.error,
            cost_usd=row.cost_usd,
            created_at=row.created_at,
            updated_at=row.updated_at,
            steps_done=row.steps_done,
            verdict=Verdict.model_validate(vrow.payload) if vrow else None,
            evidence=[
                EvidenceItem.model_validate(e) for e in (row.state or {}).get("retrieve", {}).get("evidence", [])
            ],
        )

    async def events(self, user_id: str, run_id: str, after: int) -> list[RunEvent]:
        if await self.repo.get_for_user(run_id, user_id) is None:
            raise NotFoundError("run not found")
        return [
            RunEvent(
                run_id=e.run_id,
                seq=e.seq,
                type=e.type,
                step=e.step,
                agent=e.agent,
                data=e.data,
                cost_usd=e.cost_usd,
                ts=e.ts,
            )
            for e in await self.repo.events(run_id, after)
        ]


class IdeaService:
    def __init__(self, s: AsyncSession) -> None:
        self.repo = IdeaRepo(s)

    async def list(self, user_id: str) -> list[IdeaSummary]:
        return [
            IdeaSummary(idea_id=i.id, title=i.title, source=i.source, latest_version=v, created_at=i.created_at)  # type: ignore[arg-type]
            for i, v in await self.repo.list_for_user(user_id)
        ]
