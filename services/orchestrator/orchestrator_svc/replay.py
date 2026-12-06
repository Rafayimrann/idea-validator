"""Replay a recorded run (M13, Guide §7):

    python -m orchestrator_svc.replay <run_id>                      # trace from $TRACE_URL or $TRACE_DIR
    python -m orchestrator_svc.replay <run_id> --file traces/run.jsonl
    python -m orchestrator_svc.replay <run_id> --recompute verdict  # M11 runs live with today's config

The run is re-executed by the real state machine with every service call answered from the trace:
no network, no model, no database. The report says whether every call got the same input as in the
original run (the first difference is shown) and whether the verdict is the same. Exit code 0 when it
is reproduced exactly, 1 when it diverged, 2 when it could not be replayed.

Validate runs replay end to end. A Discover run replays up to its debate and approval; each idea
it validated is its own Validate run and is replayed with its own run id."""

import argparse
import asyncio
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from contracts import RunKind, RunStatus, TraceRecord
from orchestrator_svc import actions
from orchestrator_svc.config import Budgets
from orchestrator_svc.machine import Engine, RunState
from orchestrator_svc.recording import ReplayCache, ReplayDeps, ReplayMissError
from orchestrator_svc.testing import MemStore


@dataclass
class ReplayReport:
    run_id: str
    kind: str
    status: str
    steps: list[str]
    calls: dict[str, int]
    unused: dict[str, int]
    divergences: list[str]
    recorded_verdict: dict[str, Any] | None
    replayed_verdict: dict[str, Any] | None
    error: str | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def same_verdict(self) -> bool:
        a, b = self.recorded_verdict, self.replayed_verdict
        if a is None or b is None:
            return a is b
        return (a.get("verdict"), a.get("score"), a.get("stability")) == (
            b.get("verdict"),
            b.get("score"),
            b.get("stability"),
        )

    @property
    def exit_code(self) -> int:
        if self.error:
            return 2
        return 0 if not self.divergences and self.same_verdict else 1

    def text(self) -> str:
        lines = [
            f"replay of {self.run_id} ({self.kind}): {self.status}",
            f"steps: {', '.join(self.steps)}",
            f"calls replayed: {json.dumps(self.calls, sort_keys=True)}",
        ]
        if self.unused:
            lines.append(f"recorded calls not made by the replay: {json.dumps(self.unused, sort_keys=True)}")
        lines.append(f"divergences: {len(self.divergences)}")
        lines += [f"  - {d}" for d in self.divergences[:10]]
        rv, pv = self.recorded_verdict or {}, self.replayed_verdict or {}
        lines.append(
            f"verdict: recorded {rv.get('verdict')} {rv.get('score')} {rv.get('stability')} | "
            f"replayed {pv.get('verdict')} {pv.get('score')} {pv.get('stability')} -> "
            + ("SAME" if self.same_verdict else "DIFFERENT")
        )
        lines += self.notes
        if self.error:
            lines.append(f"error: {self.error}")
        return "\n".join(lines)


def load_records(run_id: str, file: str | None = None) -> list[TraceRecord]:
    if file:
        text = Path(file).read_text(encoding="utf-8")
        return [TraceRecord.model_validate_json(line) for line in text.splitlines() if line.strip()]
    url = os.environ.get("TRACE_URL")
    if url:
        r = httpx.get(f"{url.rstrip('/')}/runs/{run_id}/trace", timeout=30.0)
        r.raise_for_status()
        return [TraceRecord.model_validate(x) for x in r.json()]
    p = Path(os.environ.get("TRACE_DIR", "traces")) / f"{run_id}.jsonl"
    return load_records(run_id, str(p)) if p.exists() else []


async def replay(
    run_id: str, records: list[TraceRecord], recompute: frozenset[str] = frozenset(), budgets: Budgets | None = None
) -> ReplayReport:
    intake = next((r for r in records if r.tool == "intake" and isinstance(r.input, dict)), None)
    if intake is None:
        return ReplayReport(run_id, "?", "NOT_REPLAYABLE", [], {}, {}, [], None, None, "trace has no intake record")
    out = intake.output if isinstance(intake.output, dict) else {}
    kind = RunKind(out.get("kind", RunKind.VALIDATE.value))
    live = None
    if recompute:
        from orchestrator_svc.testing import FakeDeps

        live = FakeDeps()  # the real M11 engine and M12 critic, in-process
    deps = ReplayDeps(records, live=live, recompute=recompute)
    store = MemStore()
    state: dict[str, Any] = {"input": intake.input}
    if out.get("child_of"):
        state["child_of"] = out["child_of"]
    store.runs[run_id] = RunState(
        run_id=run_id, status=RunStatus.QUEUED, kind=kind, state=state, idea_version_id="replay", user_id="replay"
    )
    notes: list[str] = []
    workflows = None
    if kind == RunKind.DISCOVER:
        from orchestrator_svc.discover import DISCOVER_STEPS

        upto = ("intake", "niches", "debate", "approve")
        workflows = {RunKind.DISCOVER: [s for s in DISCOVER_STEPS if s.name in upto]}
        notes.append("discover: replayed up to the approval; replay each validated idea by its own run id")
    old_url = os.environ.pop("TRACE_URL", None)  # the replay must not ship new records
    try:
        with tempfile.TemporaryDirectory() as tmp:
            engine = Engine(
                deps,  # type: ignore[arg-type]
                store,
                budgets or Budgets.load(),
                ReplayCache(records),
                trace_dir=tmp,
                workflows=workflows,
                record=False,
            )
            answers = [r.input for r in records if r.tool == "answer" and isinstance(r.input, dict)]
            approvals = [r.input for r in records if r.tool == "approve" and isinstance(r.input, dict)]
            run = await engine.run(run_id)
            for _ in range(10):
                if run.status == RunStatus.WAITING_FOR_ANSWER and answers:
                    await actions.answer(engine, run_id, answers.pop(0))
                elif run.status == RunStatus.WAITING_FOR_APPROVAL and approvals:
                    await actions.approve(engine, run_id, bool(approvals.pop(0)["approve"]))
                else:
                    break
                run = await engine.run(run_id)
    except ReplayMissError as e:
        return ReplayReport(
            run_id, kind.value, "NOT_REPLAYABLE", [], dict(deps.used), deps.remaining(), [], None, None, str(e)
        )
    finally:
        if old_url is not None:
            os.environ["TRACE_URL"] = old_url
    recorded_verdicts = [
        r.output for r in records if r.tool == "deps.verdict" and isinstance(r.output, dict) and not r.error
    ]
    n_used = deps.used.get("verdict", 0)
    recorded = (
        recorded_verdicts[n_used - 1]
        if 0 < n_used <= len(recorded_verdicts)
        else (recorded_verdicts[0] if recorded_verdicts else None)
    )
    replayed = run.state.get("verdict")
    remaining = deps.remaining()
    if remaining.get("claim"):
        # student challenges are later actions on a finished run; their calls stay unused
        notes.append(f"{remaining['claim']} student challenge(s) after the run were not replayed")
        remaining.pop("claim")
        remaining.pop("verdict", None)
    divergences = [f"{d.method}#{d.index}: {d.detail}" for d in deps.divergences]
    if remaining and kind == RunKind.VALIDATE:
        divergences.append(
            f"path: the replay ended {run.status.value} after {run.steps_done[-1] if run.steps_done else 'no step'} "
            f"without making {sum(remaining.values())} recorded call(s) ({', '.join(sorted(remaining))})"
        )
    return ReplayReport(
        run_id=run_id,
        kind=kind.value,
        status=run.status.value,
        steps=list(run.steps_done),
        calls=dict(deps.used),
        unused=remaining,
        divergences=divergences,
        recorded_verdict=recorded,
        replayed_verdict=replayed,
        error=run.error if run.status == RunStatus.FAILED else None,
        notes=notes,
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m orchestrator_svc.replay", description=__doc__.split("\n\n")[0])
    p.add_argument("run_id")
    p.add_argument("--file", help="a traces/<run_id>.jsonl file instead of the trace service")
    p.add_argument("--recompute", action="append", default=[], choices=["verdict", "claim"])
    p.add_argument("--json", action="store_true", help="print the report as JSON")
    a = p.parse_args(argv)
    records = load_records(a.run_id, a.file)
    if not records:
        print(f"no trace found for {a.run_id}", file=sys.stderr)
        return 2
    report = asyncio.run(replay(a.run_id, records, frozenset(a.recompute)))
    if a.json:
        print(json.dumps(report.__dict__ | {"same_verdict": report.same_verdict}, default=str, indent=2))
    else:
        print(report.text())
    return report.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
