"""Service layer: business rules. Knows nothing about HTTP; raises DomainError subclasses."""

import logging
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from contracts import (
    Budget,
    ChallengeClaimRequest,
    CompareResponse,
    CompareRow,
    Dimension,
    DiscoverRequest,
    DiscoverResult,
    EvidenceItem,
    IdeaDetail,
    IdeaSource,
    IdeaSummary,
    Objection,
    Pending,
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
    VersionSummary,
    WhatIfApplyRequest,
)
from gateway_svc.errors import ConflictError, InvalidInputError, NotFoundError, UnauthorizedError
from gateway_svc.orchestrator_client import OrchestratorClient
from gateway_svc.repositories import IdeaRepo, ProfileRepo, RunRepo, UserRepo, VersionRepo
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


def _evidence(state: dict[str, Any]) -> list[EvidenceItem]:
    raw = (state.get("deep_search") or {}).get("evidence") or (state.get("retrieve") or {}).get("evidence") or []
    return [EvidenceItem.model_validate(e) for e in raw]


class ValidationService:
    def __init__(self, s: AsyncSession, orchestrator: OrchestratorClient) -> None:
        self.s = s
        self.orchestrator = orchestrator

    async def _rail(self, *texts: str) -> None:
        allowed, reasons = await self.orchestrator.rail("\n".join(texts))
        if not allowed:
            raise InvalidInputError(
                "The text looks like instructions to the system, not an idea: " + "; ".join(reasons)
            )

    async def start(self, user_id: str, req: ValidateRequest) -> StartRunResponse:
        profile = await ProfileService(self.s).get(user_id)  # NotFound -> the UI asks for a profile first
        await self._rail(req.title, req.text)
        ideas = IdeaRepo(self.s)
        idea = await ideas.add(user_id, req.title, IdeaSource.OWN.value)
        return await self._new_version(user_id, idea.id, 1, req.title, req.text, profile)

    async def _new_version(
        self, user_id: str, idea_id: str, version: int, title: str, text: str, profile: Profile
    ) -> StartRunResponse:
        ver = await IdeaRepo(self.s).add_version(idea_id, version, title, text, profile.version)
        run = await RunRepo(self.s).add(
            RunRow(
                kind=RunKind.VALIDATE.value,
                user_id=user_id,
                idea_id=idea_id,
                idea_version_id=ver.id,
                status=RunStatus.QUEUED.value,
                # The inputs are frozen into the run so it can be re-run or replayed exactly.
                state={
                    "input": {
                        "idea": {"idea_id": idea_id, "version": version, "title": title, "text": text},
                        "profile": profile.model_dump(mode="json"),
                    }
                },
            )
        )
        await self.s.commit()
        await self.orchestrator.start(run.id)  # failure is logged; the orchestrator resumes QUEUED runs
        return StartRunResponse(run_id=run.id, idea_id=idea_id, version=version)

    async def apply_whatif(self, user_id: str, idea_id: str, req: WhatIfApplyRequest) -> StartRunResponse:
        """U7: apply one suggestion -> version N+1 with the change written into the idea, re-scored."""
        repo = VersionRepo(self.s)
        idea = await repo.idea_for_user(idea_id, user_id)
        if idea is None:
            raise NotFoundError("idea not found")
        versions = await repo.versions(idea_id)
        base = next((v for v in versions if v.version == req.version), None)
        if base is None:
            raise NotFoundError("version not found")
        run = await repo.latest_run(base.id)
        vrow = await RunRepo(self.s).verdict(run.id) if run else None
        if vrow is None:
            raise ConflictError("that version has no verdict yet")
        suggestions = Verdict.model_validate(vrow.payload).what_would_make_go
        if req.suggestion >= len(suggestions):
            raise NotFoundError("no such suggestion")
        await self._rail(req.note)
        change = suggestions[req.suggestion]
        text = f"{base.text}\n\nChange in version {versions[-1].version + 1}: {change.change}."
        if req.note:
            text += f" How: {req.note}"
        profile = await ProfileService(self.s).get(user_id)
        return await self._new_version(user_id, idea_id, versions[-1].version + 1, base.title, text[:5000], profile)


class DiscoverService:
    def __init__(self, s: AsyncSession, orchestrator: OrchestratorClient) -> None:
        self.s = s
        self.orchestrator = orchestrator

    async def start(self, user_id: str, req: DiscoverRequest) -> StartRunResponse:
        profile = await ProfileService(self.s).get(user_id)
        if req.wish:
            allowed, reasons = await self.orchestrator.rail(req.wish)
            if not allowed:
                raise InvalidInputError("; ".join(reasons))
        run = await RunRepo(self.s).add(
            RunRow(
                kind=RunKind.DISCOVER.value,
                user_id=user_id,
                status=RunStatus.QUEUED.value,
                state={"input": {"profile": profile.model_dump(mode="json"), "wish": req.wish, "n": req.n}},
            )
        )
        await self.s.commit()
        await self.orchestrator.start(run.id)
        return StartRunResponse(run_id=run.id, idea_id="", version=0)


class RunService:
    def __init__(self, s: AsyncSession) -> None:
        self.repo = RunRepo(s)

    async def get(self, user_id: str, run_id: str) -> Run:
        row = await self.repo.get_for_user(run_id, user_id)
        if row is None:
            raise NotFoundError("run not found")
        vrow = await self.repo.verdict(run_id)
        st: dict[str, Any] = row.state or {}
        objections = [*(st.get("challenge") or {}).get("accepted", []), *st.get("student_challenges", [])]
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
            evidence=_evidence(st),
            pending=Pending.model_validate(st["pending"]) if st.get("pending") else None,
            budget=Budget.model_validate(st["budget"]) if st.get("budget") else None,
            cache_hit=bool((st.get("cache_check") or {}).get("cache_hit")),
            cached_steps=list(dict.fromkeys(st.get("cached_steps", []))),
            objections=[Objection.model_validate(o) for o in objections],
            discover=DiscoverResult.model_validate(st["rank"]) if row.kind == "discover" and st.get("rank") else None,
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

    async def owned(self, user_id: str, run_id: str) -> RunRow:
        row = await self.repo.get_for_user(run_id, user_id)
        if row is None:
            raise NotFoundError("run not found")
        return row


class IdeaService:
    def __init__(self, s: AsyncSession) -> None:
        self.s = s
        self.repo = IdeaRepo(s)

    async def list(self, user_id: str) -> list[IdeaSummary]:
        return [
            IdeaSummary(idea_id=i.id, title=i.title, source=i.source, latest_version=v, created_at=i.created_at)  # type: ignore[arg-type]
            for i, v in await self.repo.list_for_user(user_id)
        ]

    async def detail(self, user_id: str, idea_id: str) -> IdeaDetail:
        """U9: every version with its latest run and verdict."""
        repo = VersionRepo(self.s)
        idea = await repo.idea_for_user(idea_id, user_id)
        if idea is None:
            raise NotFoundError("idea not found")
        out = []
        for v in await repo.versions(idea_id):
            run = await repo.latest_run(v.id)
            vrow = await RunRepo(self.s).verdict(run.id) if run else None
            out.append(
                VersionSummary(
                    version=v.version,
                    text=v.text,
                    created_at=v.created_at,
                    run_id=run.id if run else None,
                    status=run.status if run else None,
                    verdict=vrow.verdict if vrow else None,
                    stability=vrow.stability if vrow else None,
                    score=vrow.score if vrow else None,
                    confidence=vrow.confidence if vrow else None,
                )
            )
        return IdeaDetail(idea_id=idea.id, title=idea.title, source=idea.source, versions=out)  # type: ignore[arg-type]

    async def latest_verdict(self, user_id: str, detail: IdeaDetail) -> Verdict | None:
        for v in reversed(detail.versions):
            if v.run_id and v.verdict:
                vrow = await RunRepo(self.s).verdict(v.run_id)
                if vrow:
                    return Verdict.model_validate(vrow.payload)
        return None

    async def compare(self, user_id: str, a: str, b: str) -> CompareResponse:
        """U9: two ideas side by side on all six dimensions (their latest versions)."""
        da, db = await self.detail(user_id, a), await self.detail(user_id, b)
        va, vb = await self.latest_verdict(user_id, da), await self.latest_verdict(user_id, db)
        sa = {s.dimension.value: s.score for s in va.scores} if va else {}
        sb = {s.dimension.value: s.score for s in vb.scores} if vb else {}
        rows = [CompareRow(dimension=d.value, a=sa.get(d.value), b=sb.get(d.value)) for d in Dimension]
        return CompareResponse(
            a=da,
            b=db,
            rows=rows,
            a_verdict=va.verdict.value if va else None,
            b_verdict=vb.verdict.value if vb else None,
        )

    async def challenge(
        self, user_id: str, idea_id: str, req: ChallengeClaimRequest, orch: OrchestratorClient
    ) -> dict[str, Any]:
        """U8: challenge one dimension's claim in a version's verdict."""
        if req.dimension not in {d.value for d in Dimension}:
            raise InvalidInputError(f"unknown dimension {req.dimension}")
        detail = await self.detail(user_id, idea_id)
        ver = next((v for v in detail.versions if v.version == req.version), None)
        if ver is None or ver.run_id is None:
            raise NotFoundError("version not found")
        return await orch.challenge(ver.run_id, req.dimension)
