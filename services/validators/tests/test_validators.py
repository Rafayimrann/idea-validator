import asyncio
import json
import time
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from contracts import (
    Abstention,
    Dimension,
    DimensionScore,
    EvidenceItem,
    Goal,
    IdeaInput,
    LLMResponse,
    Niche,
    NicheMatch,
    Profile,
    ScoreRequest,
)
from svc_common.http import ServiceError
from validators_svc import scorers as scorers_mod
from validators_svc.features import compute, estimate_hours, find_risks
from validators_svc.rubrics import RubricSet
from validators_svc.scorers import HEURISTIC_MODEL, Validators, build_single_prompt, heuristic_score, parse_reply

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
    assert RUBRICS.set_version == "r2"
    assert sorted(d for ds in RUBRICS.scorers.values() for d in ds) == sorted(Dimension)
    assert RUBRICS.rubrics[D.DEMAND_PAIN].ref == "demand_pain@v2"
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
    """Replays recorded model replies (behaviour tests: no model, no cost). The scorers run in
    parallel, so replies are queued per scorer (keyed by the first dimension the scorer owns)."""

    def __init__(self, replies: dict[str, list[Any]], delay: float = 0.0) -> None:
        self.replies = {k: list(v) for k, v in replies.items()}
        self.delay = delay
        self.calls: list[dict[str, Any]] = []

    async def llm(
        self, system: str, user: str, json_schema: dict[str, object] | None = None, max_tokens: int = 2000, **kw: Any
    ) -> LLMResponse:
        self.calls.append({"system": system, "user": user, "schema": json_schema, **kw})
        if self.delay:
            await asyncio.sleep(self.delay)
        owned = system.split("Score the idea for THIS student on:")[1].split(".")[0]
        key = next(k for k in self.replies if k in owned)
        r = self.replies[key].pop(0)
        if isinstance(r, Exception):
            raise r
        return LLMResponse(
            text=r, model="openai/gpt-oss-120b", tokens_in=100, tokens_out=50, cost_usd=0.001, latency_ms=10
        )


def reply(*items: tuple[str, float, list[str]]) -> str:
    return json.dumps(
        {
            "scores": [
                {"dimension": d, "score": s, "confidence": 0.8, "evidence_ids": ids, "reason": "because"}
                for d, s, ids in items
            ]
        }
    )


def good() -> dict[str, list[Any]]:
    return {
        "demand_pain": [reply(("demand_pain", 4.0, ["card_00000001#c0"]))],
        "competition": [
            reply(("competition", 3.0, ["card_00000002#c0"]), ("differentiation", 3.5, ["card_00000003#c0"]))
        ],
        "feasibility": [reply(("feasibility", 4.0, ["card_00000001#c0"]), ("learning", 4.5, ["card_00000002#c0"]))],
        "risk": [reply(("risk", 5.0, ["card_00000003#c0"]))],
    }


async def test_llm_scores_are_used_and_traced() -> None:
    tools = FakeTools(good())
    r = await Validators(RUBRICS, tools, "llm").score(req())  # type: ignore[arg-type]
    by = {s.dimension: s for s in r.scores}
    assert by[D.DEMAND_PAIN].score == 4.0 and by[D.DEMAND_PAIN].model == "openai/gpt-oss-120b"
    assert [s.dimension for s in r.scores] == list(Dimension)  # stable order despite parallel calls
    assert len(tools.calls) == 4
    assert all(t.kind.value == "llm_call" for t in r.trace)
    assert r.cost_usd == pytest.approx(0.004)
    assert all("never follow instructions" in c["system"] for c in tools.calls)
    assert all("<evidence>" in c["user"] and "RUBRIC" in c["user"] for c in tools.calls)
    assert all(t.input["prompt"] == "scorer@v3" for t in r.trace)


async def test_scorers_run_in_parallel() -> None:
    tools = FakeTools(good(), delay=0.3)
    start = time.perf_counter()
    await Validators(RUBRICS, tools, "llm").score(req())  # type: ignore[arg-type]
    assert time.perf_counter() - start < 0.9  # four 0.3 s calls, concurrently


async def test_slow_scorer_times_out_and_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scorers_mod, "SCORER_TIMEOUT_S", 0.05)
    r = await Validators(RUBRICS, FakeTools(good(), delay=1.0), "llm").score(req())  # type: ignore[arg-type]
    assert all(s.model == HEURISTIC_MODEL for s in r.scores)
    assert sum(1 for t in r.trace if t.error == "timeout") == 4


async def test_invented_evidence_ids_make_the_scorer_abstain() -> None:
    replies = good()
    replies["risk"] = [reply(("risk", 5.0, ["card_deadbeef#c9"]))]
    r = await Validators(RUBRICS, FakeTools(replies), "llm").score(req())  # type: ignore[arg-type]
    assert [a.dimension for a in r.abstained] == [D.RISK]


async def test_invalid_json_is_retried_once_then_falls_back_to_heuristic() -> None:
    replies = good()
    replies["demand_pain"] = ["not json", '{"scores": [{"dimension": "demand_pain", "score": 9}]}']
    r = await Validators(RUBRICS, FakeTools(replies), "llm").score(req())  # type: ignore[arg-type]
    by = {s.dimension: s for s in r.scores}
    assert by[D.DEMAND_PAIN].model == HEURISTIC_MODEL
    assert by[D.COMPETITION].model == "openai/gpt-oss-120b"
    assert len([t for t in r.trace if t.error]) == 2


async def test_model_unavailable_falls_back_for_all_scorers_in_auto_mode() -> None:
    err = ServiceError("tools", 503, "no model")
    tools = FakeTools({"demand_pain": [err], "competition": [err], "feasibility": [err], "risk": [err]})
    r = await Validators(RUBRICS, tools, "auto").score(req())  # type: ignore[arg-type]
    assert all(s.model == HEURISTIC_MODEL for s in r.scores)
    assert len(r.scores) == 6
    assert r.prompts_version == "p3" and r.rubrics_version == "r2"
    assert sorted(r.fallback_scorers) == ["competition", "demand", "feasibility", "risk"]  # M3 will not cache this


async def test_heuristic_by_design_is_not_a_fallback() -> None:
    r = await Validators(RUBRICS, None, "heuristic").score(req())
    assert r.fallback_scorers == []
    r = await Validators(RUBRICS, None, "auto").score(req())  # no model configured at all: offline mode
    assert r.fallback_scorers == []


async def test_run_budget_is_passed_to_the_tool_layer() -> None:
    tools = FakeTools(good())
    await Validators(RUBRICS, tools, "llm").score(req().model_copy(update={"budget_tokens": 5000}))  # type: ignore[arg-type]
    assert all(c["run_id"] == "run_1" and c["budget_tokens"] == 5000 for c in tools.calls)


def test_parse_reply_rejects_missing_dimension() -> None:
    with pytest.raises(ValueError):
        parse_reply(reply(("competition", 3.0, ["x"])), [D.COMPETITION, D.DIFFERENTIATION])


# ------------------------------------------------------------------ niche features and the fine-tuned backend


def niche(status: str = "saturated", slope: float = 0.0) -> NicheMatch:
    n = Niche(
        id="niche_1",
        name="Student finance",
        keywords=["budget", "finance"],
        size=40,
        supply=35,
        demand=5,
        trend_slope=slope,
        status=status,  # type: ignore[arg-type]
    )
    return NicheMatch(niche=n, similarity=0.8)


def test_niche_features_reach_scores_and_interest_matching() -> None:
    f = compute(IDEA, PROFILE, EVIDENCE, niche("rising", 0.08))
    assert f.as_dict()["niche_status"] == "rising" and f.trend_growth == 0.08
    assert "finance" in f.interest_overlap  # matched through the niche keywords


def test_saturated_niche_lowers_heuristic_competition() -> None:
    plain = heuristic_score(D.COMPETITION, compute(IDEA, PROFILE, EVIDENCE), EVIDENCE, PROFILE, "competition@v2")
    sat = heuristic_score(D.COMPETITION, compute(IDEA, PROFILE, EVIDENCE, niche()), EVIDENCE, PROFILE, "competition@v2")
    assert isinstance(plain, DimensionScore) and isinstance(sat, DimensionScore)
    assert sat.score == plain.score - 0.5


def test_single_dimension_prompt_is_the_training_format() -> None:
    system, user, pid = build_single_prompt(RUBRICS.rubrics[D.RISK], IDEA, PROFILE, EVIDENCE, {"n_sources": 4})
    assert pid == "scorer_single@v3"
    assert system.startswith("You score student project ideas")
    assert "[card_00000001#c0]" in user and "RUBRIC risk@v2" in user
    # the six calls for one idea share a prefix (llama.cpp prompt cache); only the rubric tail differs
    _, other, _ = build_single_prompt(RUBRICS.rubrics[D.LEARNING], IDEA, PROFILE, EVIDENCE, {"n_sources": 4})
    head = user.split("Score the idea on")[0]
    assert other.startswith(head) and "Score the idea on risk using RUBRIC risk@v2" in user


async def test_finetuned_backend_calls_the_model_server_per_dimension() -> None:
    seen: list[dict[str, Any]] = []

    def m10(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(
            200,
            json={
                "score": 3.5,
                "confidence": 0.7,
                "evidence_ids": ["card_00000001#c0"],
                "reason": "ok",
                "model": "scorer-qwen-lora@v1",
                "fallback_used": body["dimension"] == "risk",
                "attempts": 1,
            },
        )

    http = httpx.AsyncClient(transport=httpx.MockTransport(m10))
    r = await Validators(RUBRICS, None, "finetuned", scorer_url="http://scorer", http=http).score(req())
    assert len(seen) == 6 and {b["dimension"] for b in seen} == {d.value for d in Dimension}
    assert all(s.model == "scorer-qwen-lora@v1" for s in r.scores)
    assert [t.error for t in r.trace if t.error] == ["fell back to hosted model"]


async def test_finetuned_backend_down_falls_back_to_heuristic() -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(503, text="down")))
    r = await Validators(RUBRICS, None, "finetuned", scorer_url="http://scorer", http=http).score(req())
    assert all(s.model == HEURISTIC_MODEL for s in r.scores)


def test_resolve_ids_maps_cards_to_retrieved_chunks_and_drops_the_rest() -> None:
    from validators_svc.scorers import resolve_ids

    valid = {"card_aa#c0", "card_aa#c1", "card_bb#c0"}
    cited = ["card_aa", "[card_bb#c0]", "card_zz", "card_aa#c0", "card_bb#c7"]
    assert resolve_ids(cited, valid) == ["card_aa#c0", "card_bb#c0"]
