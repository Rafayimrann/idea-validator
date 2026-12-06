"""Test doubles for M3: an in-memory run store, and dependencies that run the REAL M9 heuristic
scorers and question logic, the REAL M11 engine, the REAL M12 critic (overlap rule) and the REAL M8
agents (offline fallbacks) in-process. Only search, the niche map and the network are faked."""

import json
from datetime import UTC, datetime
from typing import Any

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
    Niche,
    NicheMatch,
    NicheMatchRequest,
    NicheMatchResponse,
    ObjectionVerdict,
    Question,
    QuestionsRequest,
    RunKind,
    RunStatus,
    ScoreRequest,
    ScoreResponse,
    SearchRequest,
    SearchResponse,
    SkepticRequest,
    SkepticResponse,
    Verdict,
    VerdictRequest,
)
from orchestrator_svc.machine import RunState

NOW = datetime(2026, 11, 1, tzinfo=UTC)


def ev(n: int, source: str, score: float = 0.72, quote: str = "students overspend on rent and food") -> EvidenceItem:
    return EvidenceItem(
        evidence_id=f"card_{n:08d}#c0",
        card_id=f"card_{n:08d}",
        card_name=f"P{n}",
        quote=quote,
        source=source,
        url=f"https://example.org/{n}",  # type: ignore[arg-type]
        retrieved_at=NOW,
        score=score,
    )


def default_evidence() -> list[EvidenceItem]:
    return [ev(1, "hackernews"), ev(2, "github"), ev(3, "hackernews"), ev(4, "github")]


class MemStore:
    def __init__(self) -> None:
        self.runs: dict[str, RunState] = {}
        self.events: list[tuple[str, str, str | None, dict[str, Any]]] = []
        self.verdicts: dict[str, Verdict] = {}
        self.children = 0

    async def load(self, run_id: str) -> RunState:
        return self.runs[run_id]

    async def save_progress(self, run: RunState) -> None:
        self.runs[run.run_id] = run

    async def add_event(
        self,
        run_id: str,
        type: str,
        step: str | None,
        data: dict[str, Any],
        cost_usd: float = 0.0,
        agent: str | None = None,
    ) -> None:
        self.events.append((run_id, type, step, data))

    async def save_verdict(self, run: RunState, verdict: Verdict) -> None:
        self.verdicts[run.run_id] = verdict

    async def create_child(self, parent: RunState, title: str, text: str) -> str:
        self.children += 1
        cid = f"{parent.run_id}_child{self.children}"
        self.runs[cid] = RunState(
            run_id=cid,
            status=RunStatus.QUEUED,
            kind=RunKind.VALIDATE,
            idea_version_id=f"ver_{cid}",
            user_id=parent.user_id,
            state={
                "input": {
                    "idea": {"idea_id": f"idea_{cid}", "version": 1, "title": title, "text": text},
                    "profile": parent.state["intake"]["profile"],
                },
                "child_of": parent.run_id,
            },
        )
        return cid

    def types(self, run_id: str) -> list[str]:
        return [t for r, t, _, _ in self.events if r == run_id]


class FakeDeps:
    def __init__(
        self,
        evidence: list[EvidenceItem] | None = None,
        deep_evidence: list[EvidenceItem] | None = None,
        fail: dict[str, int] | None = None,
    ) -> None:
        from critic_svc.judge import Critic
        from validators_svc.rubrics import RubricSet
        from validators_svc.scorers import Validators
        from verdict_svc.config import EngineConfig

        self.evidence = default_evidence() if evidence is None else evidence
        self.deep_evidence = deep_evidence
        self.indexed: list[IndexRequest] = []
        self.fail = dict(fail or {})
        self.calls: list[str] = []
        self.validators = Validators(RubricSet.load(), None, "heuristic")
        self.critic = Critic(None)
        self.cfg = EngineConfig.load()
        self.tokens = 0

    def _hit(self, name: str) -> None:
        self.calls.append(name)
        if self.fail.get(name, 0) > 0:
            self.fail[name] -= 1
            raise ConnectionError(f"{name} unreachable")

    async def search(self, req: SearchRequest) -> SearchResponse:
        self._hit("search")
        items = self.deep_evidence if (self.indexed and self.deep_evidence is not None) else self.evidence
        return SearchResponse(items=items, embed_model="test", mode=req.mode)

    async def index(self, req: IndexRequest) -> IndexResponse:
        self._hit("index")
        self.indexed.append(req)
        return IndexResponse(added=len(req.cards), updated=0, skipped=0, chunks=len(req.cards))

    async def chunks(self, ids: list[str]) -> list[EvidenceItem]:
        self._hit("chunks")
        return [e for e in self.evidence if e.evidence_id in ids]

    async def fetch(self, req: FetchRequest) -> FetchResponse:
        self._hit("fetch")
        body: dict[str, Any]
        if "algolia" in req.url:
            body = {
                "hits": [
                    {
                        "objectID": "99",
                        "title": "Show HN: Rent splitter",
                        "story_text": "split rent",
                        "created_at": "2026-10-01T00:00:00Z",
                    }
                ]
            }
        else:
            body = {
                "items": [
                    {
                        "name": "rentsplit",
                        "description": "Split rent with roommates",
                        "html_url": "https://github.com/a/rentsplit",
                        "topics": [],
                        "created_at": "2026-01-01T00:00:00Z",
                    }
                ]
            }
        return FetchResponse(
            url=req.url,
            status=200,
            content_type="application/json",
            text=json.dumps(body),
            from_cache=False,
            fetched_at=NOW,
        )

    async def questions(self, req: QuestionsRequest) -> list[Question]:
        from validators_svc.questions import questions_for

        self._hit("questions")
        return questions_for(req.idea, req.profile)

    async def score(self, req: ScoreRequest) -> ScoreResponse:
        self._hit("score")
        return await self.validators.score(req)

    async def verdict(self, req: VerdictRequest) -> Verdict:
        from verdict_svc.engine import decide

        self._hit("verdict")
        return decide(req, self.cfg)

    async def niche_match(self, req: NicheMatchRequest) -> NicheMatchResponse:
        self._hit("niche_match")
        n = Niche(
            id="niche_1",
            name="Student finance",
            keywords=["budget"],
            size=30,
            supply=20,
            demand=6,
            trend_slope=0.05,
            status="rising",
        )
        return NicheMatchResponse(matches=[NicheMatch(niche=n, similarity=0.8)])

    async def gaps(self, limit: int) -> list[Gap]:
        self._hit("gaps")
        return [
            Gap(
                id="gap_1",
                niche_id="niche_1",
                niche_name="Student finance",
                title="Unmet need",
                description="People ask: How do I split rent?",
                evidence_ids=["card_00000001#c0"],
                demand=6,
                supply=2,
                score=2.0,
            )
        ]

    async def ideate(self, req: IdeateRequest) -> IdeateResponse:
        from ideation_svc.agents import ideate

        self._hit("ideate")
        return await ideate(req, None)

    async def gap_analysis(self, req: GapAnalysisRequest) -> IdeaProposal:
        from ideation_svc.agents import analyse_gaps

        self._hit("gap_analysis")
        return await analyse_gaps(req, None)

    async def skeptic(self, req: SkepticRequest) -> SkepticResponse:
        from ideation_svc.agents import object_to

        self._hit("skeptic")
        return await object_to(req, None)

    async def challenge(self, req: ChallengeRequest) -> ChallengeResponse:
        from critic_svc.judge import ClaimToJudge

        self._hit("challenge")
        claims = [ClaimToJudge(o.objection_id, o.text, o.evidence_ids) for o in req.objections]
        judged = await self.critic.judge(claims, req.evidence)
        ok = {j.claim_id for j in judged if j.supported}
        return ChallengeResponse(
            verdicts=[ObjectionVerdict(objection_id=j.claim_id, accepted=j.supported, reason=j.reason) for j in judged],
            accepted=[o for o in req.objections if o.objection_id in ok],
            model=self.critic.model,
        )

    async def claim(self, req: ClaimChallengeRequest) -> ClaimChallengeResponse:
        from critic_svc.judge import ClaimToJudge

        self._hit("claim")
        [j] = await self.critic.judge([ClaimToJudge("c", req.score.reason, req.score.evidence_ids)], req.evidence)
        return ClaimChallengeResponse(
            dimension=req.score.dimension, outcome="defended" if j.supported else "removed", reason=j.reason
        )

    async def versions(self) -> dict[str, Any]:
        return {
            "validators": {"set_version": "r2", "prompts_version": "p1"},
            "verdict": {"engine_version": "m11@v1"},
            "llm": {"model": "test"},
        }

    async def usage(self, run_id: str) -> dict[str, int]:
        return {"tokens": self.tokens, "pages": 0}
