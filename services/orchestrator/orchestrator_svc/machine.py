"""M3 Orchestrator: the Validate and Discover workflows as explicit, testable state machines.

A run is a list of named steps. After every step its output is stored in the run's `state` and the
step is added to `steps_done`, so a restarted orchestrator resumes at the first unfinished step.
A step can also PAUSE the run:
    WAITING_FOR_ANSWER    a clarifying question whose answer could change the verdict (U5)
    WAITING_FOR_APPROVAL  an expensive step (deep search, validating many ideas) needs a yes (U4)
The API stores the answer or decision in `state` and re-queues the run, which continues from the
paused step. Every step writes trace records and progress events; budgets cap tokens and steps.

Statuses: QUEUED -> RUNNING -> (WAITING_FOR_* -> QUEUED -> RUNNING)* -> SUCCEEDED | FAILED
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from prometheus_client import Counter, Histogram

from contracts import Pending, RunKind, RunStatus, TraceKind, Verdict
from orchestrator_svc.cache import Cache, MemoryCache
from orchestrator_svc.config import Budgets
from orchestrator_svc.deps import Deps
from svc_common.tracing import Tracer

RUNS = Counter("orchestrator_runs_total", "Runs that reached a final or paused state", ["kind", "status"])
STEP_SECONDS = Histogram(
    "orchestrator_step_seconds",
    "Step duration",
    ["kind", "step"],
    buckets=(0.05, 0.25, 1, 2.5, 5, 10, 30, 60, 180, 600),
)
STEP_FAILURES = Counter("orchestrator_step_failures_total", "Step attempts that raised", ["step"])
RUN_TOKENS = Histogram(
    "orchestrator_run_tokens",
    "Model tokens per finished run",
    ["kind"],
    buckets=(0, 1e3, 5e3, 1e4, 2e4, 4e4, 8e4, 1.6e5),
)
CACHE_HITS = Counter("orchestrator_cache_hits_total", "Verdict or step cache hits", ["what"])

log = logging.getLogger("orchestrator")

STEP_ATTEMPTS = 2
STEP_TIMEOUT_S = 180.0
LONG_STEP_TIMEOUT_S = 900.0  # the debate and validating several ideas take longer


class RunStore(Protocol):
    """Persistence of run state. Postgres in store.py, in memory in tests."""

    async def load(self, run_id: str) -> "RunState": ...
    async def save_progress(self, run: "RunState") -> None: ...
    async def add_event(
        self,
        run_id: str,
        type: str,
        step: str | None,
        data: dict[str, Any],
        cost_usd: float = 0.0,
        agent: str | None = None,
    ) -> None: ...
    async def save_verdict(self, run: "RunState", verdict: Verdict) -> None: ...
    async def create_child(self, parent: "RunState", title: str, text: str) -> str: ...


@dataclass
class RunState:
    run_id: str
    status: RunStatus
    state: dict[str, Any]
    kind: RunKind = RunKind.VALIDATE
    steps_done: list[str] = field(default_factory=list)
    current_step: str | None = None
    cost_usd: float = 0.0
    error: str | None = None
    idea_version_id: str | None = None
    user_id: str = ""


@dataclass
class Pause:
    pending: Pending


@dataclass
class Ctx:
    deps: Deps
    store: RunStore
    budgets: Budgets
    cache: Cache
    tracer: Tracer
    engine: "Engine"

    async def event(self, run: RunState, type: str, step: str | None, data: dict[str, Any], **kw: Any) -> None:
        await self.store.add_event(run.run_id, type, step, data, **kw)


Handler = Callable[[Ctx, RunState], Awaitable["dict[str, Any] | Pause"]]


@dataclass(frozen=True)
class Step:
    name: str
    handler: Handler
    long: bool = False


class Engine:
    def __init__(
        self,
        deps: Deps,
        store: RunStore,
        budgets: Budgets,
        cache: Cache | None = None,
        trace_dir: str | None = None,
        workflows: dict[RunKind, list[Step]] | None = None,
        record: bool = True,
    ) -> None:
        self.record = record
        self.deps = deps
        self.store = store
        self.budgets = budgets
        self.cache = cache or MemoryCache()
        self.trace_dir = trace_dir
        if workflows is None:
            from orchestrator_svc.discover import DISCOVER_STEPS
            from orchestrator_svc.validate import VALIDATE_STEPS

            workflows = {RunKind.VALIDATE: VALIDATE_STEPS, RunKind.DISCOVER: DISCOVER_STEPS}
        self.workflows = workflows

    def budget_for(self, kind: RunKind) -> dict[str, int]:
        if kind == RunKind.DISCOVER:
            return {
                "tokens_used": 0,
                "budget_tokens": self.budgets.discover_tokens,
                "steps": 0,
                "max_steps": self.budgets.discover_max_steps,
            }
        return {
            "tokens_used": 0,
            "budget_tokens": self.budgets.validate_tokens,
            "steps": 0,
            "max_steps": self.budgets.validate_max_steps,
            "pages_budget": self.budgets.deep_search_pages,
        }

    def context(self, tracer: Tracer) -> Ctx:
        """Steps see dependencies and the cache through recorders, so every call lands in the trace
        and the run can be replayed (orchestrator_svc.replay). A replay passes record=False."""
        from orchestrator_svc.recording import RecordingCache, RecordingDeps

        if not self.record:
            return Ctx(self.deps, self.store, self.budgets, self.cache, tracer, self)
        return Ctx(
            RecordingDeps(self.deps, tracer), self.store, self.budgets, RecordingCache(self.cache, tracer), tracer, self
        )

    async def run(self, run_id: str) -> RunState:
        run = await self.store.load(run_id)
        if run.status in (
            RunStatus.SUCCEEDED,
            RunStatus.FAILED,
            RunStatus.WAITING_FOR_ANSWER,
            RunStatus.WAITING_FOR_APPROVAL,
        ):
            return run
        tracer = Tracer(run_id, "orchestrator", self.trace_dir)
        ctx = self.context(tracer)
        run.state.setdefault("budget", self.budget_for(run.kind))
        run.state.pop("pending", None)
        run.status = RunStatus.RUNNING
        await self.store.save_progress(run)
        await ctx.event(run, "status", None, {"status": run.status.value})
        for step in self.workflows[run.kind]:
            if step.name in run.steps_done:
                continue  # resumed run: this step's output is already stored
            budget = run.state["budget"]
            budget["steps"] += 1
            if budget["steps"] > budget["max_steps"]:
                return await self._fail(ctx, run, step.name, f"step budget exceeded ({budget['max_steps']} steps)")
            run.current_step = step.name
            await self.store.save_progress(run)
            await ctx.event(run, "step_started", step.name, {})
            t0 = time.perf_counter()
            outcome = await self._run_step(ctx, run, step)
            STEP_SECONDS.labels(run.kind.value, step.name).observe(time.perf_counter() - t0)
            if outcome is None:
                return await self._fail(ctx, run, step.name, run.error or "step failed")
            if isinstance(outcome, Pause):
                run.status = (
                    RunStatus.WAITING_FOR_ANSWER
                    if outcome.pending.kind == "question"
                    else RunStatus.WAITING_FOR_APPROVAL
                )
                run.state["pending"] = outcome.pending.model_dump(mode="json")
                await self.store.save_progress(run)
                await ctx.event(run, outcome.pending.kind, step.name, outcome.pending.model_dump(mode="json"))
                tracer.record(TraceKind.DECISION, tool=step.name, output={"paused": outcome.pending.kind})
                RUNS.labels(run.kind.value, run.status.value).inc()
                return run
            outcome.pop("_tokens", None)
            cost = float(outcome.pop("_cost", 0.0) or 0.0)
            for k in [k for k in outcome if k.startswith("_")]:  # step-internal flags such as _no_cache
                outcome.pop(k)
            usage = await ctx.deps.usage(run.run_id)  # M5 counts every model call of this run
            tokens = usage["tokens"] - budget["tokens_used"]
            budget["tokens_used"] = usage["tokens"]
            budget["pages_used"] = usage["pages"]
            run.cost_usd = round(run.cost_usd + cost, 6)
            run.state[step.name] = outcome
            run.steps_done.append(step.name)
            run.error = None
            await self.store.save_progress(run)
            await ctx.event(run, "step_finished", step.name, {"summary": _summary(outcome)}, cost_usd=cost)
            if tokens:
                await ctx.event(
                    run,
                    "budget",
                    step.name,
                    {"tokens_used": budget["tokens_used"], "budget_tokens": budget["budget_tokens"]},
                )
        run.status = RunStatus.SUCCEEDED
        run.current_step = None
        RUNS.labels(run.kind.value, run.status.value).inc()
        RUN_TOKENS.labels(run.kind.value).observe(run.state["budget"].get("tokens_used", 0))
        await self.store.save_progress(run)
        await ctx.event(run, "status", None, {"status": run.status.value})
        return run

    async def _run_step(self, ctx: Ctx, run: RunState, step: Step) -> "dict[str, Any] | Pause | None":
        timeout = LONG_STEP_TIMEOUT_S if step.long else STEP_TIMEOUT_S
        for attempt in range(STEP_ATTEMPTS):
            start = time.perf_counter()
            try:
                return await asyncio.wait_for(step.handler(ctx, run), timeout=timeout)
            except Exception as e:
                msg = f"{type(e).__name__}: {e}"
                ctx.tracer.record(
                    TraceKind.DECISION,
                    tool=step.name,
                    input={"step": step.name},
                    error=msg,
                    retries=attempt,
                    latency_ms=int((time.perf_counter() - start) * 1000),
                )
                STEP_FAILURES.labels(step.name).inc()
                log.warning("run %s step %s attempt %d failed: %s", run.run_id, step.name, attempt + 1, msg)
                run.error = f"step {step.name} failed: {msg}"
        return None

    async def _fail(self, ctx: Ctx, run: RunState, step: str, error: str) -> RunState:
        run.status = RunStatus.FAILED
        RUNS.labels(run.kind.value, run.status.value).inc()
        run.error = error
        await self.store.save_progress(run)
        await ctx.event(run, "error", step, {"error": error})
        return run


def _summary(output: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "verdict",
        "stability",
        "score",
        "skipped",
        "cache_hit",
        "evidence_count",
        "questions",
        "accepted",
        "ideas",
        "survivors",
    )
    return {k: output[k] for k in keys if k in output and not isinstance(output[k], list | dict)}
