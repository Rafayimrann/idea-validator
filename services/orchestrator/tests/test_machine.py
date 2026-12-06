import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from contracts import Dimension, Goal, RunKind, RunStatus, VerdictLabel
from orchestrator_svc import actions, machine
from orchestrator_svc.config import Budgets
from orchestrator_svc.machine import Engine, RunState
from orchestrator_svc.testing import FakeDeps, MemStore, ev

BUDGETS = Budgets.load()
PROFILE: dict[str, Any] = {
    "user_id": "u_1",
    "skills": ["python", "react"],
    "hours_per_week": 10,
    "weeks_available": 12,
    "team_size": 2,
    "goal": Goal.PORTFOLIO.value,
    "interests": ["finance"],
    "version": 1,
}
IDEA = {
    "idea_id": "idea_1",
    "version": 1,
    "title": "Student budget tracker",
    "text": "A web app for students to track spending.",
}


def setup(
    tmp_path: Path,
    deps: FakeDeps | None = None,
    kind: RunKind = RunKind.VALIDATE,
    state: dict[str, Any] | None = None,
    budgets: Budgets = BUDGETS,
) -> tuple[Engine, MemStore, FakeDeps]:
    deps = deps or FakeDeps()
    store = MemStore()
    default = (
        {"input": {"idea": IDEA, "profile": PROFILE}}
        if kind == RunKind.VALIDATE
        else {"input": {"profile": PROFILE, "wish": "student finance"}}
    )
    store.runs["run_1"] = RunState(
        run_id="run_1",
        status=RunStatus.QUEUED,
        kind=kind,
        state=state or default,
        idea_version_id="ver_1",
        user_id="u_1",
    )
    return Engine(deps, store, budgets, trace_dir=str(tmp_path)), store, deps  # type: ignore[arg-type]


# ------------------------------------------------------------------ Validate


async def test_validate_happy_path_runs_every_step_and_saves(tmp_path: Path) -> None:
    engine, store, _ = setup(tmp_path)
    run = await engine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED, run.error
    assert run.steps_done == [
        "intake",
        "clarify",
        "cache_check",
        "retrieve",
        "deep_search",
        "niche",
        "score",
        "challenge",
        "verdict",
        "save",
    ]
    v = store.verdicts["run_1"]
    assert len(v.scores) == 6 and v.verdict != VerdictLabel.INSUFFICIENT_EVIDENCE
    assert run.state["deep_search"]["skipped"] == "enough evidence"
    assert run.state["niche"]["match"]["niche"]["name"] == "Student finance"
    assert run.state["score"]["scores"][0]["features"]["niche_status"] == "rising"
    lines = [json.loads(x) for x in (tmp_path / "run_1.jsonl").read_text().splitlines()]
    assert {x["tool"] for x in lines} >= {"search_kb", "questions", "score", "verdict", "save"}


async def test_skeptic_objections_accepted_by_the_critic_lower_scores(tmp_path: Path) -> None:
    near_copy = ev(5, "github", 0.9, quote="Student budget tracker web app for students to track spending")
    engine, store, _ = setup(tmp_path, FakeDeps(evidence=[*FakeDeps().evidence, near_copy]))
    run = await engine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED, run.error
    accepted = run.state["challenge"]["accepted"]
    assert {o["dimension"] for o in accepted} == {"competition", "differentiation"}
    assert store.verdicts["run_1"].penalties  # M11 applied the §5.3 penalties


async def test_clarifying_question_pauses_and_answer_resumes(tmp_path: Path) -> None:
    vague = {
        "idea_id": "idea_1",
        "version": 1,
        "title": "Revision planner",
        "text": "A tool that helps students plan revision.",
    }
    small = PROFILE | {"hours_per_week": 6, "weeks_available": 10, "team_size": 2}  # 120 h: web fits, mobile does not
    engine, store, deps = setup(tmp_path, state={"input": {"idea": vague, "profile": small}})
    run = await engine.run("run_1")
    assert run.status == RunStatus.WAITING_FOR_ANSWER
    assert [q["question_id"] for q in run.state["pending"]["questions"]] == ["platform"]
    assert "question" in store.types("run_1")
    with pytest.raises(actions.ActionError):
        await actions.answer(engine, "run_1", {"platform": "desktop"})  # not an option
    await actions.answer(engine, "run_1", {"platform": "web"})
    run = await engine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED, run.error
    assert "Platform: a web app" in run.state["clarify"]["idea"]["text"]
    assert deps.calls.count("questions") == 2  # asked again on resume; answered, so no pause


async def test_thin_evidence_asks_before_deep_search_and_approval_adds_evidence(tmp_path: Path) -> None:
    thin = [ev(1, "hackernews")]
    rich = [ev(1, "hackernews"), ev(2, "github"), ev(3, "hackernews"), ev(4, "github")]
    engine, store, deps = setup(tmp_path, FakeDeps(evidence=thin, deep_evidence=rich))
    run = await engine.run("run_1")
    assert run.status == RunStatus.WAITING_FOR_APPROVAL
    assert run.state["pending"]["approval"]["step"] == "deep_search"
    assert "fetch" not in deps.calls  # nothing fetched before the student says yes
    await actions.approve(engine, "run_1", True)
    run = await engine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED, run.error
    assert deps.calls.count("fetch") == 2 and deps.indexed
    assert run.state["deep_search"]["added_cards"] == 2
    assert store.verdicts["run_1"].verdict != VerdictLabel.INSUFFICIENT_EVIDENCE


async def test_declined_deep_search_gives_insufficient_evidence(tmp_path: Path) -> None:
    engine, store, deps = setup(tmp_path, FakeDeps(evidence=[ev(1, "hackernews")]))
    await engine.run("run_1")
    await actions.approve(engine, "run_1", False)
    run = await engine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED
    assert "fetch" not in deps.calls
    assert store.verdicts["run_1"].verdict == VerdictLabel.INSUFFICIENT_EVIDENCE


async def test_second_identical_run_is_a_visible_verdict_cache_hit(tmp_path: Path) -> None:
    engine, store, deps = setup(tmp_path)
    await engine.run("run_1")
    store.runs["run_2"] = RunState(
        run_id="run_2",
        status=RunStatus.QUEUED,
        state={"input": {"idea": IDEA, "profile": PROFILE}},
        idea_version_id="ver_2",
        user_id="u_1",
    )
    calls_before = list(deps.calls)
    run2 = await engine.run("run_2")
    assert run2.status == RunStatus.SUCCEEDED and run2.state["cache_check"]["cache_hit"]
    assert "score" not in deps.calls[len(calls_before) :]  # nothing re-scored
    assert "cache_hit" in store.types("run_2")
    assert store.verdicts["run_2"].run_id == "run_2"


async def test_verdict_from_heuristic_fallbacks_is_not_cached(tmp_path: Path) -> None:
    """The model was down (rate limit, timeout): the verdict is still given, but the next run tries again."""
    from svc_common.http import ServiceError
    from validators_svc.rubrics import RubricSet
    from validators_svc.scorers import Validators

    class DownModel:
        async def llm(self, *a: object, **kw: object) -> object:
            raise ServiceError("tools", 429, "rate limited")

    engine, store, deps = setup(tmp_path)
    deps.validators = Validators(RubricSet.load(), DownModel(), "auto")  # type: ignore[arg-type]
    run1 = await engine.run("run_1")
    assert run1.status == RunStatus.SUCCEEDED and run1.state["score"]["fallback_scorers"]
    assert not any(k.startswith("_") for k in run1.state["score"])
    store.runs["run_2"] = RunState(
        run_id="run_2",
        status=RunStatus.QUEUED,
        state={"input": {"idea": IDEA, "profile": PROFILE}},
        idea_version_id="ver_2",
        user_id="u_1",
    )
    calls_before = len(deps.calls)
    run2 = await engine.run("run_2")
    assert not run2.state["cache_check"]["cache_hit"]
    assert "score" in deps.calls[calls_before:] and "score" not in run2.state.get("cached_steps", [])


async def test_profile_change_misses_the_verdict_cache_but_reuses_retrieval(tmp_path: Path) -> None:
    engine, store, _ = setup(tmp_path)
    await engine.run("run_1")
    p2 = PROFILE | {"version": 2, "hours_per_week": 20}
    store.runs["run_2"] = RunState(
        run_id="run_2",
        status=RunStatus.QUEUED,
        state={"input": {"idea": IDEA, "profile": p2}},
        idea_version_id="ver_2",
        user_id="u_1",
    )
    run2 = await engine.run("run_2")
    assert not run2.state["cache_check"]["cache_hit"]
    assert "retrieve" in run2.state["cached_steps"] and "score" not in run2.state["cached_steps"]


async def test_step_budget_stops_the_run(tmp_path: Path) -> None:
    engine, _, _ = setup(tmp_path, budgets=replace(BUDGETS, validate_max_steps=3))
    run = await engine.run("run_1")
    assert run.status == RunStatus.FAILED and "step budget" in (run.error or "")


async def test_tool_timeout_and_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine, _, deps = setup(tmp_path, FakeDeps(fail={"search": 1}))
    run = await engine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED and deps.calls.count("search") == 2  # retried once
    engine, _, _ = setup(tmp_path, FakeDeps(fail={"search": 2}))
    run = await engine.run("run_1")
    assert run.status == RunStatus.FAILED and "retrieve" in (run.error or "")


async def test_resume_skips_finished_steps(tmp_path: Path) -> None:
    engine, _, _ = setup(tmp_path)
    done = await engine.run("run_1")
    state = {
        k: v
        for k, v in done.state.items()
        if k in ("input", "intake", "clarify", "cache_check", "retrieve", "deep_search", "niche", "score", "budget")
    }
    deps2 = FakeDeps()
    engine2, store2, _ = setup(tmp_path, deps2, state=state)
    store2.runs["run_1"].steps_done = ["intake", "clarify", "cache_check", "retrieve", "deep_search", "niche", "score"]
    run = await engine2.run("run_1")
    assert run.status == RunStatus.SUCCEEDED
    assert "score" not in deps2.calls and "verdict" in deps2.calls


async def test_student_challenge_removes_an_unsupported_claim_and_recomputes(tmp_path: Path) -> None:
    engine, store, _ = setup(tmp_path)
    run = await engine.run("run_1")
    before = store.verdicts["run_1"]
    # the heuristic's learning claim cites evidence that never mentions interests or skills
    out = await actions.challenge_claim(engine, "run_1", Dimension.LEARNING)
    assert out["result"]["outcome"] == "removed"
    after = store.verdicts["run_1"]
    assert after.penalties == {Dimension.LEARNING: 0.5}
    assert (after.score or 0) < (before.score or 0)
    assert run.state["challenges"][0]["dimension"] == "learning"


async def test_challenge_needs_a_finished_verdict(tmp_path: Path) -> None:
    engine, _, _ = setup(tmp_path)
    with pytest.raises(actions.ActionError):
        await actions.challenge_claim(engine, "run_1", Dimension.RISK)


async def test_bad_input_fails_at_intake(tmp_path: Path) -> None:
    engine, _, _ = setup(tmp_path, state={"input": {"idea": {"title": "x"}}})
    run = await engine.run("run_1")
    assert run.status == RunStatus.FAILED and "intake" in (run.error or "")


# ------------------------------------------------------------------ Discover


async def test_discover_debates_validates_survivors_and_ranks(tmp_path: Path) -> None:
    engine, store, deps = setup(tmp_path, kind=RunKind.DISCOVER, budgets=replace(BUDGETS, ask_above_fraction=10.0))
    run = await engine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED, run.error
    result = run.state["rank"]
    assert result["ideas"], "expected ranked ideas"
    assert [i["rank"] for i in result["ideas"]] == list(range(1, len(result["ideas"]) + 1))
    assert all(
        i["verdict"] in {"GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"} and i["gap_evidence_ids"]
        for i in result["ideas"]
    )
    assert len(result["rounds"]) <= 3
    assert store.children >= 1 and all(store.runs[c].status == RunStatus.SUCCEEDED for c in store.runs if "child" in c)
    assert {"ideate", "gap_analysis", "skeptic"} <= set(deps.calls)


async def test_discover_drops_ideas_defeated_with_evidence(tmp_path: Path) -> None:
    clone = ev(
        7,
        "github",
        0.95,
        quote=(
            "Student finance: a focused tool for How do I split rent? People in the Student finance niche keep asking"
        ),
    )
    deps = FakeDeps(evidence=[*FakeDeps().evidence, clone])
    engine, _, _ = setup(tmp_path, deps, kind=RunKind.DISCOVER, budgets=replace(BUDGETS, ask_above_fraction=10.0))
    run = await engine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED, run.error
    defeated = {t for r in run.state["debate"]["rounds"] for t in r["defeated"]}
    survived = {t for r in run.state["debate"]["rounds"] for t in r["survived"]}
    assert defeated and not (defeated & survived)
    assert len(run.state["debate"]["rounds"]) == BUDGETS.max_rounds  # kept looking for survivors


async def test_discover_asks_before_spending_past_the_budget(tmp_path: Path) -> None:
    tight = replace(BUDGETS, discover_tokens=1000)
    engine, store, _ = setup(tmp_path, kind=RunKind.DISCOVER, budgets=tight)
    run = await engine.run("run_1")
    assert run.status == RunStatus.WAITING_FOR_APPROVAL
    assert run.state["pending"]["approval"]["step"] == "validate_ideas"
    await actions.approve(engine, "run_1", False)
    run = await engine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED
    assert run.state["approve"]["validate"] == 1 and store.children == 1  # declined: only the best one


def test_budgets_config_limits_debate_rounds() -> None:
    raw = {
        "validate": {"tokens": 1, "max_steps": 1, "deep_search_pages": 1},
        "discover": {
            "tokens": 1,
            "max_steps": 1,
            "max_rounds": 5,
            "ideas_per_round": 1,
            "target_survivors": 1,
            "defeat_threshold": 1,
            "tokens_per_validation": 1,
        },
        "approval": {"ask_above_fraction": 1},
        "cache": {"verdict_ttl_s": 1, "step_ttl_s": 1},
    }
    with pytest.raises(ValueError):
        Budgets.from_dict(raw)


def test_step_timeouts_are_configured() -> None:
    assert machine.LONG_STEP_TIMEOUT_S > machine.STEP_TIMEOUT_S
