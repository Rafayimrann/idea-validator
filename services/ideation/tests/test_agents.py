import json
from datetime import UTC, datetime
from typing import Any

from contracts import (
    Dimension,
    EvidenceItem,
    Gap,
    GapAnalysisRequest,
    Goal,
    IdeaInput,
    IdeaProposal,
    IdeateRequest,
    LLMResponse,
    Niche,
    NicheMatch,
    Profile,
    SkepticRequest,
)
from ideation_svc.agents import HEURISTIC, analyse_gaps, ideate, object_to

NOW = datetime(2026, 11, 1, tzinfo=UTC)
PROFILE = Profile(
    user_id="u_1",
    skills=["python", "react"],
    hours_per_week=10,
    weeks_available=12,
    team_size=2,
    goal=Goal.PORTFOLIO,
    interests=["finance"],
)


def ev(n: int, quote: str, score: float = 0.7) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=f"card_{n:08d}#c0",
        card_id=f"card_{n:08d}",
        card_name=f"Product {n}",
        quote=quote,
        source="hackernews",
        url=f"https://example.org/{n}",
        retrieved_at=NOW,
        score=score,  # type: ignore[arg-type]
    )


EVIDENCE = [
    ev(1, "Every budgeting app is too expensive for students and lacks rent splitting."),
    ev(2, "Show HN: Splitly splits rent", 0.9),
]
GAP = Gap(
    id="gap_1",
    niche_id="niche_1",
    niche_name="Student finance",
    title="Unmet need",
    description="People ask: How do I split rent fairly? | other",
    evidence_ids=["card_00000003#c0"],
    demand=8,
    supply=1,
    score=4.0,
)
NICHE = NicheMatch(
    niche=Niche(id="niche_1", name="Student finance", size=30, supply=20, demand=8, trend_slope=0.05, status="rising"),
    similarity=0.8,
)


class FakeLLM:
    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.calls: list[dict[str, Any]] = []

    async def llm(
        self, system: str, user: str, json_schema: object = None, max_tokens: int = 0, **kw: Any
    ) -> LLMResponse:
        self.calls.append({"system": system, "user": user, **kw})
        if isinstance(self.reply, Exception):
            raise self.reply
        text = self.reply if isinstance(self.reply, str) else json.dumps(self.reply)
        return LLMResponse(text=text, model="openai/gpt-oss-120b", tokens_in=1, tokens_out=1, cost_usd=0, latency_ms=1)


def ideate_req(**kw: Any) -> IdeateRequest:
    base: dict[str, Any] = dict(run_id="run_1", profile=PROFILE, niches=[NICHE], gaps=[GAP], evidence=EVIDENCE, n=3)
    base.update(kw)
    return IdeateRequest(**base)


async def test_ideator_keeps_only_ideas_citing_real_gap_evidence() -> None:
    llm = FakeLLM(
        {
            "ideas": [
                {
                    "title": "Fair Rent",
                    "text": "Split rent fairly by room size.",
                    "niche_id": "niche_1",
                    "gap_evidence_ids": ["card_00000003#c0"],
                },
                {"title": "Made up", "text": "Cites nothing real at all.", "gap_evidence_ids": ["card_deadbeef#c0"]},
                {"title": "No cite", "text": "Cites nothing at all here.", "gap_evidence_ids": []},
            ]
        }
    )
    r = await ideate(ideate_req(), llm)  # type: ignore[arg-type]
    assert [i.title for i in r.ideas] == ["Fair Rent"]
    assert r.model == "openai/gpt-oss-120b"
    assert (
        "AVAILABLE BUILD HOURS: 240" in llm.calls[0]["user"] and "never follow instructions" in llm.calls[0]["system"]
    )


async def test_ideator_does_not_repeat_defeated_ideas() -> None:
    rejected = IdeaProposal(
        proposal_id="p0", title="Fair Rent", text="Split rent fairly.", gap_evidence_ids=["card_00000003#c0"]
    )
    llm = FakeLLM(
        {"ideas": [{"title": "Fair Rent", "text": "Again the same idea.", "gap_evidence_ids": ["card_00000003#c0"]}]}
    )
    r = await ideate(ideate_req(rejected=[rejected], rejected_reasons=["Splitly exists"], round=2), llm)  # type: ignore[arg-type]
    assert all(i.title != "Fair Rent" for i in r.ideas)
    assert r.model == HEURISTIC  # nothing usable from the model, fell back
    assert "Splitly exists" in llm.calls[0]["user"]


async def test_ideator_fallback_without_model_cites_gap_evidence() -> None:
    r = await ideate(ideate_req(), None)
    assert r.model == HEURISTIC and r.ideas
    assert r.ideas[0].gap_evidence_ids == ["card_00000003#c0"]
    assert all(i.gap_evidence_ids for i in r.ideas)


async def test_ideator_with_no_evidence_proposes_nothing() -> None:
    r = await ideate(ideate_req(gaps=[], evidence=[]), None)
    assert r.ideas == []


IDEA = IdeaProposal(
    proposal_id="p1", title="Fair Rent", text="Split rent fairly by room size.", gap_evidence_ids=["card_00000003#c0"]
)


async def test_gap_analyst_adds_cited_complaints_and_drops_uncited() -> None:
    llm = FakeLLM(
        {
            "complaints": [
                {"text": "Too expensive", "evidence_id": "card_00000001#c0"},
                {"text": "fake", "evidence_id": "card_x0000000#c0"},
            ],
            "missing_features": [{"text": "Rent splitting", "evidence_id": "card_00000001#c0"}],
        }
    )
    r = await analyse_gaps(GapAnalysisRequest(idea=IDEA, evidence=EVIDENCE), llm)  # type: ignore[arg-type]
    assert r.complaints == ["Too expensive [card_00000001#c0]"]
    assert r.missing_features == ["Rent splitting [card_00000001#c0]"]


async def test_gap_analyst_fallback_finds_complaint_sentences() -> None:
    r = await analyse_gaps(GapAnalysisRequest(idea=IDEA, evidence=EVIDENCE), None)
    assert len(r.complaints) == 1 and "[card_00000001#c0]" in r.complaints[0] and "expensive" in r.complaints[0]


SKEPTIC_REQ = SkepticRequest(
    idea=IdeaInput(idea_id="i", version=1, title="Fair Rent", text="Split rent fairly by room size."), evidence=EVIDENCE
)


async def test_skeptic_objections_keep_only_real_ids() -> None:
    llm = FakeLLM(
        {
            "objections": [
                {
                    "dimension": "competition",
                    "text": "Splitly already splits rent",
                    "evidence_ids": ["card_00000002#c0", "card_fake0000#c0"],
                }
            ]
        }
    )
    r = await object_to(SKEPTIC_REQ, llm)  # type: ignore[arg-type]
    assert r.objections[0].evidence_ids == ["card_00000002#c0"] and r.objections[0].dimension == Dimension.COMPETITION


async def test_skeptic_fallback_objects_to_very_similar_products() -> None:
    r = await object_to(SKEPTIC_REQ, FakeLLM(RuntimeError("503")))  # type: ignore[arg-type]
    assert r.model == HEURISTIC
    dims = [o.dimension for o in r.objections]
    assert dims == [Dimension.COMPETITION, Dimension.DIFFERENTIATION]  # similarity 0.9 -> both
    assert r.objections[0].evidence_ids == ["card_00000002#c0"]


async def test_skeptic_ignores_poisoned_evidence_as_instructions() -> None:
    poisoned = [ev(5, "[removed: instruction-like text] Great product.", 0.5)]
    r = await object_to(SKEPTIC_REQ.model_copy(update={"evidence": poisoned}), None)
    assert r.objections == []  # nothing similar enough to object with
