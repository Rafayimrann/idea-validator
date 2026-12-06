"""Student actions on a run: answer questions (U5), approve or decline (U4), challenge a claim (U8)."""

from typing import Any

from contracts import (
    ClaimChallengeRequest,
    ClaimChallengeResponse,
    Dimension,
    EvidenceItem,
    Objection,
    RunStatus,
    TraceKind,
    Verdict,
)
from orchestrator_svc import validate
from orchestrator_svc.machine import Engine, RunState
from svc_common.tracing import Tracer


class ActionError(ValueError):
    pass


async def answer(engine: Engine, run_id: str, answers: dict[str, str]) -> RunState:
    run = await engine.store.load(run_id)
    if run.status != RunStatus.WAITING_FOR_ANSWER:
        raise ActionError(f"run is {run.status.value}, not waiting for an answer")
    asked = {
        q["question_id"]: {o["value"] for o in q["options"]} for q in run.state.get("pending", {}).get("questions", [])
    }
    for qid, value in answers.items():
        if qid not in asked or value not in asked[qid]:
            raise ActionError(f"'{value}' is not an option for question '{qid}'")
    run.state.setdefault("answers", {}).update(answers)
    Tracer(run_id, "orchestrator", engine.trace_dir).record(TraceKind.DECISION, tool="answer", input=answers)
    run.status = RunStatus.QUEUED
    await engine.store.save_progress(run)
    await engine.store.add_event(run_id, "status", None, {"status": "QUEUED", "answered": list(answers)})
    return run


async def approve(engine: Engine, run_id: str, decision: bool) -> RunState:
    run = await engine.store.load(run_id)
    if run.status != RunStatus.WAITING_FOR_APPROVAL:
        raise ActionError(f"run is {run.status.value}, not waiting for an approval")
    step = run.state["pending"]["approval"]["step"]
    run.state.setdefault("approvals", {})[step] = decision
    Tracer(run_id, "orchestrator", engine.trace_dir).record(
        TraceKind.DECISION, tool="approve", input={"step": step, "approve": decision}
    )
    run.status = RunStatus.QUEUED
    await engine.store.save_progress(run)
    await engine.store.add_event(run_id, "status", None, {"status": "QUEUED", "approved": decision, "step": step})
    return run


async def challenge_claim(engine: Engine, run_id: str, dimension: Dimension) -> dict[str, Any]:
    """U8: the critic re-checks one score's claim against its evidence. If it is not supported, the
    claim is removed: it counts as an accepted objection (M11 applies the penalty) and the verdict is
    recomputed by the engine, never adjusted by a model."""
    run = await engine.store.load(run_id)
    if run.status != RunStatus.SUCCEEDED or "verdict" not in run.state:
        raise ActionError("only a finished verdict can be challenged")
    v = Verdict.model_validate(run.state["verdict"])
    score = next((s for s in v.scores if s.dimension == dimension), None)
    if score is None:
        raise ActionError(f"the verdict has no score for {dimension.value}")
    evidence = [
        EvidenceItem.model_validate(e)
        for e in (run.state.get("deep_search", {}).get("evidence") or run.state["retrieve"]["evidence"])
    ]
    tracer = Tracer(run_id, "orchestrator", engine.trace_dir)
    ctx = engine.context(tracer)
    result: ClaimChallengeResponse = await ctx.deps.claim(
        ClaimChallengeRequest(run_id=run_id, score=score, evidence=evidence)
    )
    record: dict[str, Any] = {"dimension": dimension.value, "outcome": result.outcome, "reason": result.reason}
    if result.outcome == "removed":
        n = len(run.state.get("student_challenges", []))
        run.state.setdefault("student_challenges", []).append(
            Objection(
                objection_id=f"student_{n}",
                dimension=dimension,
                text=f"Claim removed after a challenge: {score.reason[:300]}",
                evidence_ids=score.evidence_ids,
            ).model_dump(mode="json")
        )
        run.state["verdict"] = await validate.verdict(ctx, run)
        await engine.store.save_verdict(run, Verdict.model_validate(run.state["verdict"]))
        record["new_verdict"] = run.state["verdict"]["verdict"]
    run.state.setdefault("challenges", []).append(record)
    await engine.store.save_progress(run)
    await engine.store.add_event(run_id, "agent", "challenge", record, agent="critic")
    return {"result": result.model_dump(mode="json"), "verdict": run.state["verdict"]}
