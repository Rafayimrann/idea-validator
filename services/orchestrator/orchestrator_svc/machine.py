"""M3 Validate workflow as an explicit, testable state machine (Phase 1: linear).

    intake -> retrieve -> score -> verdict -> save -> SUCCEEDED
                                (any step fails twice) -> FAILED

After every step its output is stored in the run's `state` and the step is added to `steps_done`,
so a restarted orchestrator resumes at the first unfinished step instead of losing the run.
Every step writes trace records (M13 seed) and a progress event for the UI.

Phase 2 adds: WAITING_FOR_ANSWER / WAITING_FOR_APPROVAL, parallel scorers, the challenge step,
budgets, and step caching by input hash.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from contracts import (
    EvidenceItem,
    IdeaInput,
    Profile,
    RunStatus,
    ScoreRequest,
    ScoreResponse,
    SearchRequest,
    SearchResponse,
    TraceKind,
    TraceRecord,
    Verdict,
    VerdictRequest,
)
from svc_common.tracing import Tracer

log = logging.getLogger("orchestrator")

STEPS = ["intake", "retrieve", "score", "verdict", "save"]
STEP_TIMEOUT_S = 180.0
STEP_ATTEMPTS = 2
EVIDENCE_K = 12


class Deps(Protocol):
    """What the machine needs from other services. Tests pass fakes."""

    async def search(self, req: SearchRequest) -> SearchResponse: ...
    async def score(self, req: ScoreRequest) -> ScoreResponse: ...
    async def verdict(self, req: VerdictRequest) -> Verdict: ...


class RunStore(Protocol):
    """Persistence of run state. Implemented on Postgres in store.py, in memory in tests."""

    async def load(self, run_id: str) -> "RunState": ...
    async def save_progress(self, run: "RunState") -> None: ...
    async def add_event(
        self, run_id: str, type: str, step: str | None, data: dict[str, Any], cost_usd: float = 0.0
    ) -> None: ...
    async def save_verdict(self, run: "RunState", verdict: Verdict) -> None: ...


@dataclass
class RunState:
    run_id: str
    status: RunStatus
    state: dict[str, Any]
    steps_done: list[str] = field(default_factory=list)
    current_step: str | None = None
    cost_usd: float = 0.0
    error: str | None = None
    idea_version_id: str | None = None


class ValidateMachine:
    def __init__(self, deps: Deps, store: RunStore, trace_dir: str | None = None) -> None:
        self.deps = deps
        self.store = store
        self.trace_dir = trace_dir
        self.handlers: dict[str, Callable[[RunState, Tracer], Awaitable[dict[str, Any]]]] = {
            "intake": self._intake,
            "retrieve": self._retrieve,
            "score": self._score,
            "verdict": self._verdict,
            "save": self._save,
        }

    async def run(self, run_id: str) -> RunState:
        run = await self.store.load(run_id)
        tracer = Tracer(run_id, "orchestrator", self.trace_dir)
        if run.status in (RunStatus.SUCCEEDED, RunStatus.FAILED):
            return run
        run.status = RunStatus.RUNNING
        await self.store.save_progress(run)
        await self.store.add_event(run_id, "status", None, {"status": run.status.value})
        for step in STEPS:
            if step in run.steps_done:
                continue  # resumed run: this step's output is already stored
            run.current_step = step
            await self.store.save_progress(run)
            await self.store.add_event(run_id, "step_started", step, {})
            ok = await self._run_step(run, step, tracer)
            if not ok:
                run.status = RunStatus.FAILED
                await self.store.save_progress(run)
                await self.store.add_event(run_id, "error", step, {"error": run.error})
                return run
        run.status = RunStatus.SUCCEEDED
        run.current_step = None
        await self.store.save_progress(run)
        await self.store.add_event(run_id, "status", None, {"status": run.status.value})
        return run

    async def _run_step(self, run: RunState, step: str, tracer: Tracer) -> bool:
        for attempt in range(STEP_ATTEMPTS):
            start = time.perf_counter()
            try:
                output = await asyncio.wait_for(self.handlers[step](run, tracer), timeout=STEP_TIMEOUT_S)
            except Exception as e:
                latency = int((time.perf_counter() - start) * 1000)
                msg = f"{type(e).__name__}: {e}"
                tracer.record(
                    TraceKind.DECISION, tool=step, input={"step": step}, error=msg, retries=attempt, latency_ms=latency
                )
                log.warning("run %s step %s attempt %d failed: %s", run.run_id, step, attempt + 1, msg)
                run.error = f"step {step} failed: {msg}"
                continue
            latency = int((time.perf_counter() - start) * 1000)
            run.state[step] = output
            run.steps_done.append(step)
            run.error = None
            await self.store.save_progress(run)
            await self.store.add_event(
                run.run_id, "step_finished", step, {"latency_ms": latency, "summary": _summary(step, output)}
            )
            return True
        return False

    # ---------------------------------------------------------------- steps

    async def _intake(self, run: RunState, tracer: Tracer) -> dict[str, Any]:
        inp = run.state.get("input") or {}
        idea = IdeaInput.model_validate(inp.get("idea"))
        profile = Profile.model_validate(inp.get("profile"))
        tracer.record(TraceKind.DECISION, tool="intake", input=inp, output={"ok": True})
        # Phase 2: ask clarifying questions here (WAITING_FOR_ANSWER) when an answer could flip the verdict.
        return {"idea": idea.model_dump(mode="json"), "profile": profile.model_dump(mode="json")}

    async def _retrieve(self, run: RunState, tracer: Tracer) -> dict[str, Any]:
        idea = IdeaInput.model_validate(run.state["intake"]["idea"])
        req = SearchRequest(query=f"{idea.title}. {idea.text}", k=EVIDENCE_K)
        start = time.perf_counter()
        resp = await self.deps.search(req)
        tracer.record(
            TraceKind.TOOL_CALL,
            agent="retriever",
            tool="search_kb",
            input=req.model_dump(mode="json"),
            output=resp.model_dump(mode="json"),
            latency_ms=int((time.perf_counter() - start) * 1000),
        )
        return {"evidence": [e.model_dump(mode="json") for e in resp.items], "embed_model": resp.embed_model}

    async def _score(self, run: RunState, tracer: Tracer) -> dict[str, Any]:
        req = ScoreRequest(
            run_id=run.run_id,
            idea=IdeaInput.model_validate(run.state["intake"]["idea"]),
            profile=Profile.model_validate(run.state["intake"]["profile"]),
            evidence=[EvidenceItem.model_validate(e) for e in run.state["retrieve"]["evidence"]],
        )
        start = time.perf_counter()
        resp = await self.deps.score(req)
        parent = tracer.record(
            TraceKind.TOOL_CALL,
            agent="validators",
            tool="score",
            input={"n_evidence": len(req.evidence)},
            output={"scores": len(resp.scores), "abstained": [a.model_dump(mode="json") for a in resp.abstained]},
            cost_usd=resp.cost_usd,
            latency_ms=int((time.perf_counter() - start) * 1000),
        )
        for rec in resp.trace:  # the scorers' own model calls, renumbered into this run's trace
            _copy_child(tracer, rec, parent.step_id)
        run.cost_usd = round(run.cost_usd + resp.cost_usd, 6)
        await self.store.add_event(run.run_id, "llm_call", "score", {"calls": len(resp.trace)}, cost_usd=resp.cost_usd)
        return resp.model_dump(mode="json", exclude={"trace"})

    async def _verdict(self, run: RunState, tracer: Tracer) -> dict[str, Any]:
        intake = run.state["intake"]
        scored = ScoreResponse.model_validate(run.state["score"])
        profile = Profile.model_validate(intake["profile"])
        req = VerdictRequest(
            idea_id=intake["idea"]["idea_id"],
            version=intake["idea"]["version"],
            run_id=run.run_id,
            goal=profile.goal,
            scores=scored.scores,
            gate_inputs=scored.gate_inputs,
            rubrics_version=scored.rubrics_version,
        )
        verdict = await self.deps.verdict(req)
        tracer.record(
            TraceKind.DECISION,
            agent="verdict_engine",
            tool="verdict",
            input=req.model_dump(mode="json"),
            output=verdict.model_dump(mode="json"),
        )
        return verdict.model_dump(mode="json")

    async def _save(self, run: RunState, tracer: Tracer) -> dict[str, Any]:
        verdict = Verdict.model_validate(run.state["verdict"])
        await self.store.save_verdict(run, verdict)
        tracer.record(TraceKind.DECISION, tool="save", output={"verdict": verdict.verdict.value})
        return {"saved": True}


def _copy_child(tracer: Tracer, rec: TraceRecord, parent: int) -> None:
    data = rec.model_dump(
        exclude={"run_id", "step_id", "parent_step", "ts", "kind", "agent", "tool", "input", "output"}
    )
    tracer.record(
        rec.kind, agent=rec.agent, tool=rec.tool, input=rec.input, output=rec.output, parent_step=parent, **data
    )


def _summary(step: str, output: dict[str, Any]) -> dict[str, Any]:
    if step == "retrieve":
        return {"evidence": len(output.get("evidence", []))}
    if step == "score":
        return {"scores": len(output.get("scores", [])), "abstained": len(output.get("abstained", []))}
    if step == "verdict":
        return {k: output.get(k) for k in ("verdict", "stability", "score", "confidence")}
    return {}


def utcnow() -> datetime:
    return datetime.now(UTC)
