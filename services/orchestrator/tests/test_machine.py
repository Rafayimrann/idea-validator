import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from contracts import (
    EvidenceItem,
    RunStatus,
    ScoreRequest,
    ScoreResponse,
    SearchRequest,
    SearchResponse,
    Verdict,
    VerdictLabel,
    VerdictRequest,
)
from orchestrator_svc import machine as m
from orchestrator_svc.machine import RunState, ValidateMachine
from validators_svc.rubrics import RubricSet
from validators_svc.scorers import Validators
from verdict_svc.config import EngineConfig
from verdict_svc.engine import decide

NOW = datetime(2026, 11, 1, tzinfo=UTC)


def ev(n: int, source: str) -> EvidenceItem:
    return EvidenceItem(
        evidence_id=f"card_{n:08d}#c0",
        card_id=f"card_{n:08d}",
        card_name=f"P{n}",
        quote="students overspend",
        source=source,
        url=f"https://example.org/{n}",
        retrieved_at=NOW,
        score=0.72,  # type: ignore[arg-type]
    )


INPUT = {
    "idea": {
        "idea_id": "idea_1",
        "version": 1,
        "title": "Student budget tracker",
        "text": "A web app for students to track spending.",
    },
    "profile": {
        "user_id": "u_1",
        "skills": ["python", "react"],
        "hours_per_week": 10,
        "weeks_available": 12,
        "team_size": 2,
        "goal": "portfolio",
        "interests": ["finance"],
    },
}


class MemStore:
    def __init__(self) -> None:
        self.runs: dict[str, RunState] = {}
        self.events: list[tuple[str, str | None]] = []
        self.verdicts: dict[str, Verdict] = {}

    async def load(self, run_id: str) -> RunState:
        return self.runs[run_id]

    async def save_progress(self, run: RunState) -> None:
        self.runs[run.run_id] = run

    async def add_event(
        self, run_id: str, type: str, step: str | None, data: dict[str, Any], cost_usd: float = 0.0
    ) -> None:
        self.events.append((type, step))

    async def save_verdict(self, run: RunState, verdict: Verdict) -> None:
        self.verdicts[run.run_id] = verdict


class FakeDeps:
    """Fake search, but the real M9 heuristic scorers and the real M11 engine."""

    def __init__(self, evidence: list[EvidenceItem] | None = None, fail_search: int = 0, slow: float = 0.0) -> None:
        self.evidence = (
            evidence
            if evidence is not None
            else [ev(1, "hackernews"), ev(2, "github"), ev(3, "hackernews"), ev(4, "github")]
        )
        self.fail_search = fail_search
        self.slow = slow
        self.calls: list[str] = []
        self.validators = Validators(RubricSet.load(), None, "heuristic")
        self.cfg = EngineConfig.load()

    async def search(self, req: SearchRequest) -> SearchResponse:
        self.calls.append("search")
        if self.slow:
            await asyncio.sleep(self.slow)
        if self.fail_search > 0:
            self.fail_search -= 1
            raise ConnectionError("kb unreachable")
        return SearchResponse(items=self.evidence, embed_model="test")

    async def score(self, req: ScoreRequest) -> ScoreResponse:
        self.calls.append("score")
        return await self.validators.score(req)

    async def verdict(self, req: VerdictRequest) -> Verdict:
        self.calls.append("verdict")
        return decide(req, self.cfg)


def setup(
    tmp_path: Path, deps: FakeDeps, steps_done: list[str] | None = None, state: dict[str, Any] | None = None
) -> tuple[ValidateMachine, MemStore]:
    store = MemStore()
    store.runs["run_1"] = RunState(
        run_id="run_1",
        status=RunStatus.QUEUED,
        state=state or {"input": INPUT},
        steps_done=steps_done or [],
        idea_version_id="ver_1",
    )
    return ValidateMachine(deps, store, trace_dir=str(tmp_path)), store  # type: ignore[arg-type]


async def test_happy_path_produces_a_saved_verdict_and_a_trace(tmp_path: Path) -> None:
    deps = FakeDeps()
    machine, store = setup(tmp_path, deps)
    run = await machine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED, run.error
    assert run.steps_done == m.STEPS
    v = store.verdicts["run_1"]
    assert v.verdict != VerdictLabel.INSUFFICIENT_EVIDENCE  # 4 sources on 2 platforms
    assert len(v.scores) == 6
    lines = [json.loads(x) for x in (tmp_path / "run_1.jsonl").read_text().splitlines()]
    assert [x["step_id"] for x in lines] == list(range(1, len(lines) + 1))
    assert {x["tool"] for x in lines} >= {"search_kb", "score", "verdict", "save"}
    assert ("step_finished", "save") in store.events


async def test_one_platform_gives_insufficient_evidence(tmp_path: Path) -> None:
    deps = FakeDeps(evidence=[ev(1, "hackernews"), ev(2, "hackernews"), ev(3, "hackernews")])
    machine, store = setup(tmp_path, deps)
    await machine.run("run_1")
    assert store.verdicts["run_1"].verdict == VerdictLabel.INSUFFICIENT_EVIDENCE


async def test_empty_source_still_finishes_with_insufficient_evidence(tmp_path: Path) -> None:
    machine, store = setup(tmp_path, FakeDeps(evidence=[]))
    run = await machine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED
    assert store.verdicts["run_1"].verdict == VerdictLabel.INSUFFICIENT_EVIDENCE


async def test_a_failed_step_is_retried_once(tmp_path: Path) -> None:
    deps = FakeDeps(fail_search=1)
    machine, _ = setup(tmp_path, deps)
    run = await machine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED
    assert deps.calls.count("search") == 2


async def test_two_failures_fail_the_run_and_stop(tmp_path: Path) -> None:
    deps = FakeDeps(fail_search=2)
    machine, store = setup(tmp_path, deps)
    run = await machine.run("run_1")
    assert run.status == RunStatus.FAILED
    assert run.error is not None and "retrieve" in run.error
    assert "score" not in deps.calls
    assert ("error", "retrieve") in store.events


async def test_tool_timeout_fails_the_step(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(m, "STEP_TIMEOUT_S", 0.05)
    machine, _ = setup(tmp_path, FakeDeps(slow=1.0))
    run = await machine.run("run_1")
    assert run.status == RunStatus.FAILED
    assert "TimeoutError" in (run.error or "")


async def test_resume_skips_finished_steps(tmp_path: Path) -> None:
    deps = FakeDeps()
    first, store = setup(tmp_path, deps)
    await first.run("run_1")
    done = store.runs["run_1"]
    # simulate a crash after "score": keep the stored outputs, forget later steps
    state = {k: v for k, v in done.state.items() if k in ("input", "intake", "retrieve", "score")}
    deps2 = FakeDeps()
    machine, _ = setup(tmp_path, deps2, steps_done=["intake", "retrieve", "score"], state=state)
    run = await machine.run("run_1")
    assert run.status == RunStatus.SUCCEEDED
    assert deps2.calls == ["verdict"]


async def test_bad_input_fails_at_intake(tmp_path: Path) -> None:
    machine, _ = setup(tmp_path, FakeDeps(), state={"input": {"idea": {"title": "x"}}})
    run = await machine.run("run_1")
    assert run.status == RunStatus.FAILED and "intake" in (run.error or "")


async def test_finished_runs_are_not_rerun(tmp_path: Path) -> None:
    deps = FakeDeps()
    machine, store = setup(tmp_path, deps)
    store.runs["run_1"].status = RunStatus.SUCCEEDED
    await machine.run("run_1")
    assert deps.calls == []
