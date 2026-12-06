"""Calls from M3 to the other services. `Deps` is the interface the state machine uses; tests
pass an in-memory fake, production uses HttpDeps."""

import os
from typing import Any, Protocol

import httpx

from contracts import (
    ChallengeRequest,
    ChallengeResponse,
    ClaimChallengeRequest,
    ClaimChallengeResponse,
    EvidenceItem,
    FetchRequest,
    FetchResponse,
    Gap,
    GapAnalysisRequest,
    IdeaProposal,
    IdeateRequest,
    IdeateResponse,
    IndexRequest,
    IndexResponse,
    NicheMatchRequest,
    NicheMatchResponse,
    Question,
    QuestionsRequest,
    ScoreRequest,
    ScoreResponse,
    SearchRequest,
    SearchResponse,
    SkepticRequest,
    SkepticResponse,
    Verdict,
    VerdictRequest,
)
from svc_common.http import ServiceError, post_model


class Deps(Protocol):
    async def search(self, req: SearchRequest) -> SearchResponse: ...
    async def index(self, req: IndexRequest) -> IndexResponse: ...
    async def chunks(self, ids: list[str]) -> list[EvidenceItem]: ...
    async def fetch(self, req: FetchRequest) -> FetchResponse: ...
    async def questions(self, req: QuestionsRequest) -> list[Question]: ...
    async def score(self, req: ScoreRequest) -> ScoreResponse: ...
    async def verdict(self, req: VerdictRequest) -> Verdict: ...
    async def niche_match(self, req: NicheMatchRequest) -> NicheMatchResponse: ...
    async def gaps(self, limit: int) -> list[Gap]: ...
    async def ideate(self, req: IdeateRequest) -> IdeateResponse: ...
    async def gap_analysis(self, req: GapAnalysisRequest) -> IdeaProposal: ...
    async def skeptic(self, req: SkepticRequest) -> SkepticResponse: ...
    async def challenge(self, req: ChallengeRequest) -> ChallengeResponse: ...
    async def claim(self, req: ClaimChallengeRequest) -> ClaimChallengeResponse: ...
    async def versions(self) -> dict[str, Any]: ...
    async def usage(self, run_id: str) -> dict[str, int]: ...


def _url(name: str, default: str) -> str:
    return os.environ.get(name, default).rstrip("/")


class HttpDeps:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.c = client
        self.kb = _url("KB_URL", "http://kb:8000")
        self.validators = _url("VALIDATORS_URL", "http://validators:8000")
        self.verdict_url = _url("VERDICT_URL", "http://verdict:8000")
        self.analyst = _url("ANALYST_URL", "http://analyst:8000")
        self.ideation = _url("IDEATION_URL", "http://ideation:8000")
        self.critic = _url("CRITIC_URL", "http://critic:8000")
        self.tools = _url("TOOLS_URL", "http://tools:8000")

    async def search(self, req: SearchRequest) -> SearchResponse:
        return await post_model(self.c, f"{self.kb}/search", req, SearchResponse, "kb")

    async def index(self, req: IndexRequest) -> IndexResponse:
        return await post_model(self.c, f"{self.kb}/index", req, IndexResponse, "kb")

    async def chunks(self, ids: list[str]) -> list[EvidenceItem]:
        if not ids:
            return []
        r = await self.c.get(f"{self.kb}/chunks", params={"ids": ",".join(ids)})
        if r.status_code >= 400:
            raise ServiceError("kb", r.status_code, r.text)
        return [EvidenceItem.model_validate(x) for x in r.json()]

    async def fetch(self, req: FetchRequest) -> FetchResponse:
        return await post_model(self.c, f"{self.tools}/fetch", req, FetchResponse, "tools")

    async def questions(self, req: QuestionsRequest) -> list[Question]:
        r = await self.c.post(
            f"{self.validators}/questions", content=req.model_dump_json(), headers={"content-type": "application/json"}
        )
        if r.status_code >= 400:
            raise ServiceError("validators", r.status_code, r.text)
        return [Question.model_validate(x) for x in r.json()]

    async def score(self, req: ScoreRequest) -> ScoreResponse:
        return await post_model(self.c, f"{self.validators}/score", req, ScoreResponse, "validators")

    async def verdict(self, req: VerdictRequest) -> Verdict:
        return await post_model(self.c, f"{self.verdict_url}/verdict", req, Verdict, "verdict")

    async def niche_match(self, req: NicheMatchRequest) -> NicheMatchResponse:
        return await post_model(self.c, f"{self.analyst}/match", req, NicheMatchResponse, "analyst")

    async def gaps(self, limit: int) -> list[Gap]:
        r = await self.c.get(f"{self.analyst}/gaps", params={"limit": limit})
        if r.status_code >= 400:
            raise ServiceError("analyst", r.status_code, r.text)
        return [Gap.model_validate(x) for x in r.json()]

    async def ideate(self, req: IdeateRequest) -> IdeateResponse:
        return await post_model(self.c, f"{self.ideation}/ideate", req, IdeateResponse, "ideation")

    async def gap_analysis(self, req: GapAnalysisRequest) -> IdeaProposal:
        return await post_model(self.c, f"{self.ideation}/gap-analysis", req, IdeaProposal, "ideation")

    async def skeptic(self, req: SkepticRequest) -> SkepticResponse:
        return await post_model(self.c, f"{self.ideation}/skeptic", req, SkepticResponse, "ideation")

    async def challenge(self, req: ChallengeRequest) -> ChallengeResponse:
        return await post_model(self.c, f"{self.critic}/challenge", req, ChallengeResponse, "critic")

    async def claim(self, req: ClaimChallengeRequest) -> ClaimChallengeResponse:
        return await post_model(self.c, f"{self.critic}/claim", req, ClaimChallengeResponse, "critic")

    async def versions(self) -> dict[str, Any]:
        """The versions that decide a verdict: they are part of the verdict cache key."""
        out: dict[str, Any] = {}
        for name, url in (
            ("validators", f"{self.validators}/rubrics"),
            ("verdict", f"{self.verdict_url}/config"),
            ("llm", f"{self.tools}/llm/status"),
        ):
            try:
                r = await self.c.get(url, timeout=10.0)
                out[name] = r.json() if r.status_code < 400 else {"error": r.status_code}
            except httpx.HTTPError as e:
                out[name] = {"error": str(e)}
        return out

    async def usage(self, run_id: str) -> dict[str, int]:
        try:
            r = await self.c.get(f"{self.tools}/usage/{run_id}", timeout=5.0)
            data = r.json() if r.status_code < 400 else {}
        except httpx.HTTPError:
            data = {}
        return {"tokens": int(data.get("tokens", 0)), "pages": int(data.get("pages", 0))}
