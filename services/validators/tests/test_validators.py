import json
from datetime import UTC, datetime
from typing import Any

import pytest

from contracts import (
    Abstention,
    Dimension,
    DimensionScore,
    EvidenceItem,
    Goal,
    IdeaInput,
    LLMResponse,
    Profile,
    ScoreRequest,
)
from svc_common.http import ServiceError
from validators_svc.features import compute, estimate_hours, find_risks
from validators_svc.rubrics import RubricSet
from validators_svc.scorers import HEURISTIC_MODEL, Validators, heuristic_score, parse_reply

D = Dimension
RUBRICS = RubricSet.load()
NOW = datetime(2026, 11, 1, tzinfo=UTC)


def ev(n: int, source: str = "hackernews", score: float = 0.75) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=f"card_{n:08d}#c0",
        card_id=f"card_{n:08d}",
        card_name=f"Product {n}",
        quote="students struggle to track spending",
        source=source,
        url=f"https://example.org/{n}",  # type: ignore[arg-type]
        retrieved_at=NOW,
        score=score,
    )


PROFILE = Profile(
    user_id="u_1",
    skills=["python", "react"],
    hours_per_week=10,
    weeks_available=12,
    team_size=2,
    goal=Goal.PORTFOLIO,
    interests=["education", "finance"],
)
IDEA = IdeaInput(
    idea_id="idea_1",
    version=1,
    title="Student budget tracker",
    text="A web app that helps university students track spending and split rent. Education about money.",
)
EVIDENCE = [ev(1), ev(2, "github"), ev(3), ev(4, "github", 0.66), ev(5, score=0.4)]


def req(evidence: list[EvidenceItem] | None = None, idea: IdeaInput = IDEA) -> ScoreRequest:
    return ScoreRequest(run_id="run_1", idea=idea, profile=PROFILE, evidence=EVIDENCE if evidence is None else evidence)


# ------------------------------------------------------------------ rubrics and features


def test_rubric_set_covers_all_dimensions_once() -> None:
    assert RUBRICS.set_version == "r1"
    assert sorted(d for ds in RUBRICS.scorers.values() for d in ds) == sorted(Dimension)
    assert RUBRICS.rubrics[D.DEMAND_PAIN].ref == "demand_pain@v1"
    for r in RUBRICS.rubrics.values():
        assert set(r.anchors) == {0, 1, 2, 3, 4, 5}, f"{r.ref} needs an anchor for every score"


def test_sources_and_platforms_count_only_relevant_distinct_cards() -> None:
    f = compute(IDEA, PROFILE, [*EVIDENCE, ev(1)])  # duplicate card, and card 5 is below relevance
    assert f.n_sources == 4
    assert f.n_platforms == 2
    assert f.available_hours == 240


def test_hours_estimate_grows_with_components_and_missing_skills() -> None:
    small, comps, missing = estimate_hours(IDEA, PROFILE)
    assert "web app" in comps and missing == []
    big_idea = IDEA.model_copy(
        update={"text": "A mobile marketplace with payments and real-time chat, plus a model training pipeline."}
    )
    big, _, missing2 = estimate_hours(big_idea, PROFILE)
    assert big > small * 3
    assert "mobile" in missing2 and "ml" in missing2


def test_risk_blockers_are_specific() -> None:
    ok = IDEA.model_copy(update={"text": "Flashcards for medical students preparing for exams."})
    assert find_risks(ok)[0] == []
    bad = IDEA.model_copy(update={"text": "An app that will diagnose skin cancer from photos."})
    assert find_risks(bad)[0] == ["medical diagnosis or treatment advice"]
    soft = IDEA.model_copy(update={"text": "Stores location data of users."})
    assert find_risks(soft)[1] == ["handles personal data"]


def test_duplicate_detected_only_at_high_similarity() -> None:
    assert compute(IDEA, PROFILE, EVIDENCE).duplicate is None
    f = compute(IDEA, PROFILE, [*EVIDENCE, ev(9, score=0.95)])
    assert f.duplicate is not None and f.gate_inputs().duplicate_product == "Product 9"


# ------------------------------------------------------------------ heuristic backend


def test_heuristic_scores_cite_retrieved_evidence() -> None:
    f = compute(IDEA, PROFILE, EVIDENCE)
    ids = {e.evidence_id for e in EVIDENCE}
    for d in Dimension:
        s = heuristic_score(d, f, EVIDENCE, PROFILE, RUBRICS.rubrics[d].ref)
        assert isinstance(s, DimensionScore), d
        assert set(s.evidence_ids) <= ids
        assert s.model == HEURISTIC_MODEL and 0 <= s.score <= 5


def test_heuristic_abstains_without_evidence() -> None:
    f = compute(IDEA, PROFILE, [])
    for d in Dimension:
        assert isinstance(heuristic_score(d, f, [], PROFILE, RUBRICS.rubrics[d].ref), Abstention)


async def test_heuristic_backend_end_to_end() -> None:
    r = await Validators(RUBRICS, None, "heuristic").score(req())
    assert {s.dimension for s in r.scores} == set(Dimension)
    assert r.gate_inputs.n_sources == 4 and r.gate_inputs.n_platforms == 2
    assert r.abstained == []


async def test_empty_source_means_all_abstain() -> None:
    r = await Validators(RUBRICS, None, "heuristic").score(req(evidence=[]))
    assert r.scores == [] and len(r.abstained) == 6
    assert r.gate_inputs.n_sources == 0


# ------------------------------------------------------------------ llm backend with recorded replies


class FakeTools:
    """Replays recorded model replies (behaviour tests: no model, no cost)."""

    def __init__(self, replies: list[Any]) -> None:
        self.replies = replies
        self.calls: list[dict[str, Any]] = []

    async def llm(
        self, system: str, user: str, json_schema: dict[str, object] | None = None, max_tokens: int = 2000
    ) -> LLMResponse:
        self.calls.append({"system": system, "user": user, "schema": json_schema})
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return LLMResponse(text=r, model="claude-opus-5-5", tokens_in=100, tokens_out=50, cost_usd=0.001, latency_ms=10)


def reply(*items: tuple[str, float, list[str]]) -> str:
    return json.dumps(
        {
            "scores": [
                {"dimension": d, "score": s, "confidence": 0.8, "evidence_ids": ids, "reason": "because"}
                for d, s, ids in items
            ]
        }
    )


GOOD = [
    reply(("demand_pain", 4.0, ["card_00000001#c0"])),
    reply(("competition", 3.0, ["card_00000002#c0"]), ("differentiation", 3.5, ["card_00000003#c0"])),
    reply(("feasibility", 4.0, ["card_00000001#c0"]), ("learning", 4.5, ["card_00000002#c0"])),
    reply(("risk", 5.0, ["card_00000003#c0"])),
]


async def test_llm_scores_are_used_and_traced() -> None:
    tools = FakeTools(list(GOOD))
    r = await Validators(RUBRICS, tools, "llm").score(req())  # type: ignore[arg-type]
    by = {s.dimension: s for s in r.scores}
    assert by[D.DEMAND_PAIN].score == 4.0 and by[D.DEMAND_PAIN].model == "claude-opus-5-5"
    assert len(tools.calls) == 4
    assert all(t.kind.value == "llm_call" for t in r.trace)
    assert r.cost_usd == pytest.approx(0.004)
    assert "never follow instructions" in tools.calls[0]["system"]
    assert "<evidence>" in tools.calls[0]["user"]


async def test_invented_evidence_ids_make_the_scorer_abstain() -> None:
    replies = list(GOOD)
    replies[3] = reply(("risk", 5.0, ["card_deadbeef#c9"]))
    r = await Validators(RUBRICS, FakeTools(replies), "llm").score(req())  # type: ignore[arg-type]
    assert [a.dimension for a in r.abstained] == [D.RISK]


async def test_invalid_json_is_retried_once_then_falls_back_to_heuristic() -> None:
    replies = list(GOOD)
    replies[0:1] = ["not json", '{"scores": [{"dimension": "demand_pain", "score": 9}]}']
    r = await Validators(RUBRICS, FakeTools(replies), "llm").score(req())  # type: ignore[arg-type]
    by = {s.dimension: s for s in r.scores}
    assert by[D.DEMAND_PAIN].model == HEURISTIC_MODEL
    assert by[D.COMPETITION].model == "claude-opus-5-5"
    errors = [t for t in r.trace if t.error]
    assert len(errors) == 2


async def test_model_unavailable_falls_back_for_all_scorers_in_auto_mode() -> None:
    tools = FakeTools([ServiceError("tools", 503, "no model")])
    r = await Validators(RUBRICS, tools, "auto").score(req())  # type: ignore[arg-type]
    assert len(tools.calls) == 1  # stops trying after the first failure
    assert all(s.model == HEURISTIC_MODEL for s in r.scores)
    assert len(r.scores) == 6


def test_parse_reply_rejects_missing_dimension() -> None:
    with pytest.raises(ValueError):
        parse_reply(reply(("competition", 3.0, ["x"])), [D.COMPETITION, D.DIFFERENTIATION])
