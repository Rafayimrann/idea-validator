"""M13 replay: a recorded run re-executes from its trace alone and reproduces the same verdict."""

import json
from pathlib import Path
from typing import Any

from contracts import RunStatus, TraceRecord
from orchestrator_svc import actions
from orchestrator_svc.config import Budgets
from orchestrator_svc.machine import Engine, RunState
from orchestrator_svc.replay import load_records, main, replay
from orchestrator_svc.testing import FakeDeps, MemStore

PROFILE: dict[str, Any] = {
    "user_id": "u_1",
    "skills": ["python", "react"],
    "hours_per_week": 6,
    "weeks_available": 10,
    "team_size": 2,
    "goal": "portfolio",
    "interests": ["finance"],
    "version": 1,
}
IDEA = {
    "idea_id": "idea_1",
    "version": 1,
    "title": "Revision planner",
    "text": "A tool that helps students plan revision.",
}


async def record_run(tmp_path: Path) -> tuple[RunState, list[TraceRecord]]:
    store = MemStore()
    store.runs["run_r"] = RunState(
        run_id="run_r",
        status=RunStatus.QUEUED,
        state={"input": {"idea": IDEA, "profile": PROFILE}},
        idea_version_id="v1",
        user_id="u_1",
    )
    engine = Engine(FakeDeps(), store, Budgets.load(), trace_dir=str(tmp_path))  # type: ignore[arg-type]
    run = await engine.run("run_r")
    assert run.status == RunStatus.WAITING_FOR_ANSWER  # the question flow is part of what is replayed
    await actions.answer(engine, "run_r", {"platform": "web"})
    run = await engine.run("run_r")
    assert run.status == RunStatus.SUCCEEDED, run.error
    return run, load_records("run_r", str(tmp_path / "run_r.jsonl"))


async def test_every_service_call_is_recorded(tmp_path: Path) -> None:
    _, records = await record_run(tmp_path)
    tools = {r.tool for r in records}
    assert {"deps.search", "deps.score", "deps.verdict", "deps.questions", "answer", "intake"} <= tools
    score = next(r for r in records if r.tool == "deps.score")
    assert score.input["idea"]["title"] == "Revision planner" and score.output["scores"]


async def test_replay_reproduces_the_run_exactly(tmp_path: Path) -> None:
    run, records = await record_run(tmp_path)
    report = await replay("run_r", records)
    assert report.status == "SUCCEEDED" and report.divergences == [], report.text()
    assert report.same_verdict and report.exit_code == 0
    assert report.replayed_verdict is not None
    assert report.replayed_verdict["score"] == run.state["verdict"]["score"]
    assert report.calls["score"] == 1 and not report.unused


async def test_changed_tool_result_shows_as_divergence(tmp_path: Path) -> None:
    _, records = await record_run(tmp_path)
    search = next(r for r in records if r.tool == "deps.search")
    search.output["items"] = search.output["items"][:1]  # pretend the KB returned less evidence
    report = await replay("run_r", records)
    assert report.divergences and report.exit_code == 1
    assert any(d.startswith("path:") for d in report.divergences)  # thin evidence took another branch


async def test_recompute_verdict_uses_todays_engine(tmp_path: Path) -> None:
    _, records = await record_run(tmp_path)
    # the recorded verdict was tampered with: a live M11 recompute must disagree with it
    v = next(r for r in records if r.tool == "deps.verdict")
    v.output["verdict"] = "NO-GO"
    report = await replay("run_r", records, recompute=frozenset({"verdict"}))
    assert report.replayed_verdict is not None and report.replayed_verdict["verdict"] != "NO-GO"
    assert not report.same_verdict and report.exit_code == 1


async def test_missing_call_is_not_replayable(tmp_path: Path) -> None:
    _, records = await record_run(tmp_path)
    records = [r for r in records if r.tool != "deps.score"]
    report = await replay("run_r", records)
    assert report.exit_code in (1, 2) and report.status != "SUCCEEDED"


async def test_cli_reads_a_trace_file(tmp_path: Path, capsys: Any) -> None:
    await record_run(tmp_path)
    code = await _run_cli(["run_r", "--file", str(tmp_path / "run_r.jsonl"), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["same_verdict"] is True


async def _run_cli(argv: list[str]) -> int:
    import asyncio

    return await asyncio.to_thread(main, argv)
