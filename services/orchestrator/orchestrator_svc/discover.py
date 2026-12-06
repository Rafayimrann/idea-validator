"""Discover workflow (Description §3.1).

intake -> niches -> debate -> approve -> validate_ideas -> rank

niches          M7 matches the wish (or the student's interests) to niches; gaps and evidence are gathered
debate          up to `max_rounds` rounds: Ideator proposes -> Gap Analyst adds complaints and missing
                features -> Skeptic objects -> Critic keeps only evidence-backed objections. An idea with
                `defeat_threshold` accepted objections is defeated and dropped; the Ideator sees why.
                Stops early once `target_survivors` ideas survive.
approve         validating every survivor costs tokens: asks first if it would pass the budget (U4)
validate_ideas  each survivor becomes an idea (source "generated") with its own child Validate run
rank            GO before PIVOT before NO-GO before INSUFFICIENT_EVIDENCE, then by score
"""

from typing import Any

from contracts import (
    Approval,
    ChallengeRequest,
    DebateRound,
    DiscoverIdea,
    DiscoverResult,
    EvidenceItem,
    Gap,
    GapAnalysisRequest,
    IdeaInput,
    IdeaProposal,
    IdeateRequest,
    NicheMatch,
    NicheMatchRequest,
    Pending,
    Profile,
    RunStatus,
    SearchRequest,
    SkepticRequest,
    TraceKind,
    Verdict,
    VerdictLabel,
)
from orchestrator_svc.machine import Ctx, Pause, RunState, Step
from svc_common.guardrails import needs_approval

ORDER = {VerdictLabel.GO: 0, VerdictLabel.PIVOT: 1, VerdictLabel.NO_GO: 2, VerdictLabel.INSUFFICIENT_EVIDENCE: 3}


def _profile(run: RunState) -> Profile:
    return Profile.model_validate(run.state["intake"]["profile"])


async def intake(ctx: Ctx, run: RunState) -> dict[str, Any]:
    inp = run.state.get("input") or {}
    profile = Profile.model_validate(inp.get("profile"))
    ctx.tracer.record(TraceKind.DECISION, tool="intake", input=inp, output={"ok": True, "kind": run.kind.value})
    return {"profile": profile.model_dump(mode="json"), "wish": str(inp.get("wish", "")), "n": int(inp.get("n", 4))}


async def niches(ctx: Ctx, run: RunState) -> dict[str, Any]:
    profile = _profile(run)
    wish = run.state["intake"]["wish"]
    text = wish or ", ".join(profile.interests + profile.skills) or "software tools for students"
    matches: list[NicheMatch] = []
    try:
        matches = (await ctx.deps.niche_match(NicheMatchRequest(text=text, k=4))).matches
    except Exception as e:
        ctx.tracer.record(TraceKind.TOOL_CALL, agent="analyst", tool="match", error=str(e))
    gaps: list[Gap] = []
    try:
        niche_ids = {m.niche.id for m in matches}
        all_gaps = await ctx.deps.gaps(30)
        gaps = [g for g in all_gaps if g.niche_id in niche_ids][:6] or all_gaps[:3]
    except Exception as e:
        ctx.tracer.record(TraceKind.TOOL_CALL, agent="analyst", tool="gaps", error=str(e))
    evidence = (await ctx.deps.search(SearchRequest(query=text, k=12))).items
    gap_ids = sorted({i for g in gaps for i in g.evidence_ids})
    gap_evidence = await ctx.deps.chunks(gap_ids)
    await ctx.event(
        run,
        "agent",
        "niches",
        {"agent": "analyst", "niches": [m.niche.name for m in matches], "gaps": len(gaps)},
        agent="analyst",
    )
    return {
        "matches": [m.model_dump(mode="json") for m in matches],
        "gaps": [g.model_dump(mode="json") for g in gaps],
        "evidence": [e.model_dump(mode="json") for e in [*evidence, *gap_evidence]],
    }


async def debate(ctx: Ctx, run: RunState) -> dict[str, Any]:
    b = ctx.budgets
    st = run.state["niches"]
    matches = [NicheMatch.model_validate(m) for m in st["matches"]]
    gaps = [Gap.model_validate(g) for g in st["gaps"]]
    evidence = [EvidenceItem.model_validate(e) for e in st["evidence"]]
    profile = _profile(run)
    survivors: list[IdeaProposal] = []
    rejected: list[IdeaProposal] = []
    reasons: list[str] = []
    rounds: list[DebateRound] = []
    for rnd in range(1, b.max_rounds + 1):
        ideas = (
            await ctx.deps.ideate(
                IdeateRequest(
                    run_id=run.run_id,
                    profile=profile,
                    wish=run.state["intake"]["wish"],
                    niches=matches,
                    gaps=gaps,
                    evidence=evidence,
                    n=b.ideas_per_round,
                    round=rnd,
                    rejected=rejected,
                    rejected_reasons=reasons,
                )
            )
        ).ideas
        await ctx.event(
            run,
            "agent",
            "debate",
            {"agent": "ideator", "round": rnd, "ideas": [i.title for i in ideas]},
            agent="ideator",
        )
        log = DebateRound(round=rnd, proposed=[i.title for i in ideas])
        for idea in ideas:
            idea_ev = (await ctx.deps.search(SearchRequest(query=f"{idea.title}. {idea.text}", k=8))).items
            idea = await ctx.deps.gap_analysis(GapAnalysisRequest(run_id=run.run_id, idea=idea, evidence=idea_ev))
            as_input = IdeaInput(idea_id=idea.proposal_id, version=1, title=idea.title, text=idea.text)
            sk = await ctx.deps.skeptic(SkepticRequest(run_id=run.run_id, idea=as_input, evidence=idea_ev))
            accepted = []
            if sk.objections:
                cr = await ctx.deps.challenge(
                    ChallengeRequest(run_id=run.run_id, idea=as_input, objections=sk.objections, evidence=idea_ev)
                )
                accepted = cr.accepted
            await ctx.event(
                run,
                "agent",
                "debate",
                {"agent": "critic", "idea": idea.title, "objections": len(sk.objections), "accepted": len(accepted)},
                agent="critic",
            )
            if len(accepted) >= b.defeat_threshold:
                rejected.append(idea)
                reasons.append("; ".join(o.text[:120] for o in accepted))
                log.defeated[idea.title] = [o.text for o in accepted]
            else:
                survivors.append(idea)
                log.survived.append(idea.title)
        rounds.append(log)
        ctx.tracer.record(TraceKind.DECISION, agent="debate", tool=f"round_{rnd}", output=log.model_dump())
        if len(survivors) >= b.target_survivors:
            break
    return {
        "survivors": [s.model_dump(mode="json") for s in survivors[: b.target_survivors + 1]],
        "rounds": [r.model_dump(mode="json") for r in rounds],
    }


async def approve(ctx: Ctx, run: RunState) -> dict[str, Any] | Pause:
    n = len(run.state["debate"]["survivors"])
    budget = run.state["budget"]
    estimate = n * ctx.budgets.tokens_per_validation
    if n == 0 or not needs_approval(
        estimate, budget["tokens_used"], budget["budget_tokens"], ctx.budgets.ask_above_fraction
    ):
        return {"validate": n, "asked": False}
    decision = run.state.get("approvals", {}).get("validate_ideas")
    if decision is None:
        return Pause(
            Pending(
                kind="approval",
                approval=Approval(
                    step="validate_ideas",
                    description=(
                        f"Validate {n} surviving ideas: about {estimate} more tokens. "
                        "Decline to validate only the best one."
                    ),
                    estimated_tokens=estimate,
                    tokens_used=budget["tokens_used"],
                    budget_tokens=budget["budget_tokens"],
                ),
            )
        )
    if decision:
        budget["budget_tokens"] = max(budget["budget_tokens"], budget["tokens_used"] + estimate)
    return {"validate": n if decision else 1, "asked": True, "approved": decision}


async def validate_ideas(ctx: Ctx, run: RunState) -> dict[str, Any]:
    survivors = [IdeaProposal.model_validate(s) for s in run.state["debate"]["survivors"]][
        : run.state["approve"]["validate"]
    ]
    done: dict[str, Any] = dict(run.state.get("children", {}))
    for idea in survivors:
        child_id = done.get(idea.proposal_id, {}).get("run_id")
        if child_id is None:
            child_id = await ctx.store.create_child(run, idea.title, idea.text)
            done[idea.proposal_id] = {"run_id": child_id}
            run.state["children"] = done
            await ctx.store.save_progress(run)
        child = await ctx.engine.run(child_id)
        await ctx.event(
            run,
            "agent",
            "validate_ideas",
            {"agent": "validate", "idea": idea.title, "status": child.status.value},
            agent="validate",
        )
        done[idea.proposal_id] = {
            "run_id": child_id,
            "status": child.status.value,
            "verdict": child.state.get("verdict"),
        }
    return {"children": done}


async def rank(ctx: Ctx, run: RunState) -> dict[str, Any]:
    survivors = {s["proposal_id"]: IdeaProposal.model_validate(s) for s in run.state["debate"]["survivors"]}
    names = {m["niche"]["id"]: m["niche"]["name"] for m in run.state["niches"]["matches"]}
    out: list[DiscoverIdea] = []
    for pid, child in run.state["validate_ideas"]["children"].items():
        if child.get("status") != RunStatus.SUCCEEDED.value or not child.get("verdict"):
            continue
        v = Verdict.model_validate(child["verdict"])
        idea = survivors[pid]
        out.append(
            DiscoverIdea(
                rank=0,
                idea_id=v.idea_id,
                title=idea.title,
                text=idea.text,
                niche=names.get(idea.niche_id or "", idea.niche_id),
                verdict=v.verdict,
                stability=v.stability,
                score=v.score,
                reason=v.reasons[0] if v.reasons else "",
                gap_evidence_ids=idea.gap_evidence_ids,
            )
        )
    out.sort(key=lambda d: (ORDER[d.verdict], -(d.score or 0)))
    for i, d in enumerate(out, 1):
        d.rank = i
    result = DiscoverResult(
        ideas=out,
        rounds=[DebateRound.model_validate(r) for r in run.state["debate"]["rounds"]],
        niches=[m["niche"]["name"] for m in run.state["niches"]["matches"]],
    )
    return result.model_dump(mode="json")


DISCOVER_STEPS = [
    Step("intake", intake),
    Step("niches", niches),
    Step("debate", debate, long=True),
    Step("approve", approve),
    Step("validate_ideas", validate_ideas, long=True),
    Step("rank", rank),
]
