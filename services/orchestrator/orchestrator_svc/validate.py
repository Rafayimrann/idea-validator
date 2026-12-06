"""Validate workflow (Description §3.2), one handler per step.

intake -> clarify -> cache_check -> retrieve -> deep_search -> niche -> score -> challenge -> verdict -> save

clarify      asks only questions whose answer flips a gate (M9 /questions); pauses for the answer
cache_check  same idea + profile version + rubric/prompt/engine/model versions -> cached verdict
deep_search  when the evidence gate would fail, offers a live search (M5 via M4 converters); asks first
challenge    the Skeptic (M8) objects, the Critic (M12) keeps only evidence-backed objections;
             M11 applies the penalties
Step outputs for retrieve, niche, score and challenge are cached by input hash, so a re-run with a
changed profile or a what-if version re-computes only the steps whose inputs changed.
"""

import json
import os
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from contracts import (
    Approval,
    ChallengeRequest,
    EvidenceItem,
    FetchRequest,
    IdeaInput,
    IndexRequest,
    NicheMatch,
    NicheMatchRequest,
    Objection,
    Pending,
    Profile,
    QuestionsRequest,
    ScoreRequest,
    ScoreResponse,
    SearchRequest,
    SkepticRequest,
    TraceKind,
    Verdict,
    VerdictRequest,
)
from orchestrator_svc import cache as cachemod
from orchestrator_svc.machine import CACHE_HITS, Ctx, Pause, RunState, Step
from scouts_svc.sources import gh_repo_to_card, hn_hit_to_card

EVIDENCE_K = 12
RELEVANT_SIM = float(os.environ.get("RELEVANT_SIM", "0.62"))
_WORD = re.compile(r"[a-z][a-z0-9]{2,}")
_STOP = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "app",
    "tool",
    "students",
    "student",
    "help",
    "helps",
    "who",
    "their",
    "from",
}


# ------------------------------------------------------------------ helpers


def idea_of(run: RunState) -> IdeaInput:
    raw = run.state.get("clarify", {}).get("idea") or run.state["intake"]["idea"]
    return IdeaInput.model_validate(raw)


def profile_of(run: RunState) -> Profile:
    return Profile.model_validate(run.state["intake"]["profile"])


def evidence_of(run: RunState) -> list[EvidenceItem]:
    ds = run.state.get("deep_search", {})
    raw = ds["evidence"] if ds.get("evidence") else run.state["retrieve"]["evidence"]
    return [EvidenceItem.model_validate(e) for e in raw]


def cache_hit(run: RunState) -> bool:
    return bool(run.state.get("cache_check", {}).get("cache_hit"))


def evidence_gate_estimate(evidence: list[EvidenceItem]) -> tuple[int, int]:
    relevant = {e.card_id: e.source for e in evidence if (e.score or 0) >= RELEVANT_SIM}
    return len(relevant), len(set(relevant.values()))


async def cached_step(
    ctx: Ctx, run: RunState, name: str, inputs: Any, compute: Callable[[], Awaitable[dict[str, Any]]]
) -> dict[str, Any]:
    """Reuse a step's output when its inputs (and versions) are unchanged."""
    key = cachemod.key(f"step:{name}", inputs)
    hit = await ctx.cache.get(key)
    if hit is not None:
        run.state.setdefault("cached_steps", []).append(name)
        await ctx.event(run, "cache_hit", name, {"what": "step output"})
        CACHE_HITS.labels("step").inc()
        return dict(hit)
    out = await compute()
    if not out.get("_no_cache"):
        await ctx.cache.set(key, {k: v for k, v in out.items() if not k.startswith("_")}, ctx.budgets.step_ttl_s)
    return out


# ------------------------------------------------------------------ steps


async def intake(ctx: Ctx, run: RunState) -> dict[str, Any]:
    inp = run.state.get("input") or {}
    idea = IdeaInput.model_validate(inp.get("idea"))
    profile = Profile.model_validate(inp.get("profile"))
    ctx.tracer.record(
        TraceKind.DECISION,
        tool="intake",
        input=inp,
        output={"ok": True, "kind": run.kind.value, "child_of": run.state.get("child_of")},
    )
    return {"idea": idea.model_dump(mode="json"), "profile": profile.model_dump(mode="json")}


async def clarify(ctx: Ctx, run: RunState) -> dict[str, Any] | Pause:
    idea = IdeaInput.model_validate(run.state["intake"]["idea"])
    if run.state.get("child_of"):
        return {"idea": idea.model_dump(mode="json"), "questions": 0}  # Discover validates without questions
    questions = await ctx.deps.questions(QuestionsRequest(idea=idea, profile=profile_of(run)))
    ctx.tracer.record(
        TraceKind.TOOL_CALL, agent="validators", tool="questions", output=[q.model_dump() for q in questions]
    )
    answers: dict[str, str] = run.state.get("answers", {})
    open_q = [q for q in questions if q.question_id not in answers]
    if open_q:
        return Pause(Pending(kind="question", questions=open_q))
    extra = []
    for q in questions:
        opt = next((o for o in q.options if o.value == answers[q.question_id]), None)
        if opt is not None:
            extra.append(opt.append_text)
    if extra:
        idea = idea.model_copy(update={"text": (idea.text + " " + " ".join(extra))[:5000]})
    return {"idea": idea.model_dump(mode="json"), "questions": len(questions), "answers": answers}


async def cache_check(ctx: Ctx, run: RunState) -> dict[str, Any]:
    idea = idea_of(run)
    versions = await ctx.deps.versions()
    profile = run.state["intake"]["profile"]
    key = cachemod.key(
        "verdict",
        {
            "idea": {"title": idea.title, "text": idea.text},
            "profile": {k: v for k, v in profile.items() if k != "user_id"},
            "versions": versions,
        },
    )
    hit = None if run.state.get("child_of") else await ctx.cache.get(key)
    if hit is not None:
        await ctx.event(run, "cache_hit", "cache_check", {"what": "verdict"})
        CACHE_HITS.labels("verdict").inc()
        return {
            "cache_hit": True,
            "key": key,
            "verdict": hit["verdict"],
            "evidence": hit.get("evidence", []),
            "verdict_request": hit.get("verdict_request"),
        }
    return {"cache_hit": False, "key": key, "versions": versions}


async def retrieve(ctx: Ctx, run: RunState) -> dict[str, Any]:
    if cache_hit(run):
        return {"skipped": "verdict cache hit", "evidence": run.state["cache_check"]["evidence"]}
    idea = idea_of(run)
    req = SearchRequest(query=f"{idea.title}. {idea.text}", k=EVIDENCE_K)

    async def compute() -> dict[str, Any]:
        resp = await ctx.deps.search(req)
        ctx.tracer.record(
            TraceKind.TOOL_CALL,
            agent="retriever",
            tool="search_kb",
            input=req.model_dump(mode="json"),
            output=resp.model_dump(mode="json"),
        )
        return {
            "evidence": [e.model_dump(mode="json") for e in resp.items],
            "evidence_count": len(resp.items),
            "mode": resp.mode,
        }

    return await cached_step(ctx, run, "retrieve", req.model_dump(mode="json"), compute)


def keywords(idea: IdeaInput, n: int = 6) -> str:
    words = [w for w in _WORD.findall(f"{idea.title} {idea.text}".lower()) if w not in _STOP]
    seen: list[str] = []
    for w in words:
        if w not in seen:
            seen.append(w)
    return " ".join(seen[:n])


async def deep_search(ctx: Ctx, run: RunState) -> dict[str, Any] | Pause:
    if cache_hit(run):
        return {"skipped": "verdict cache hit"}
    evidence = evidence_of(run)
    n_sources, n_platforms = evidence_gate_estimate(evidence)
    if n_sources >= 3 and n_platforms >= 2:
        return {"skipped": "enough evidence", "n_sources": n_sources, "n_platforms": n_platforms}
    decision = run.state.get("approvals", {}).get("deep_search")
    budget = run.state["budget"]
    pages = budget.get("pages_budget", ctx.budgets.deep_search_pages)
    if decision is None:
        return Pause(
            Pending(
                kind="approval",
                approval=Approval(
                    step="deep_search",
                    description=(
                        f"Only {n_sources} relevant sources on {n_platforms} platforms. Search Hacker News and GitHub "
                        f"live for more evidence: up to {pages} pages fetched through the tool layer, "
                        "about 30 seconds, "
                        "no extra model tokens before scoring."
                    ),
                    estimated_tokens=0,
                    tokens_used=budget["tokens_used"],
                    budget_tokens=budget["budget_tokens"],
                ),
            )
        )
    if not decision:
        return {"skipped": "declined by the student", "n_sources": n_sources}
    idea = idea_of(run)
    q = keywords(idea)
    now = datetime.now(UTC)
    cards = []
    for url, params, conv in (
        ("https://hn.algolia.com/api/v1/search", {"query": q, "tags": "story", "hitsPerPage": "20"}, "hn"),
        ("https://api.github.com/search/repositories", {"q": q, "sort": "stars", "per_page": "20"}, "gh"),
    ):
        try:
            resp = await ctx.deps.fetch(
                FetchRequest(
                    url=url, params=params, caller="orchestrator:deep_search", run_id=run.run_id, budget_pages=pages
                )
            )
        except Exception as e:
            ctx.tracer.record(TraceKind.TOOL_CALL, agent="deep_search", tool=conv, input=params, error=str(e))
            continue
        data = json.loads(resp.text)
        items = data.get("hits", []) if conv == "hn" else data.get("items", [])
        for it in items:
            c = hn_hit_to_card(it, now) if conv == "hn" else gh_repo_to_card(it, now)
            if c is not None:
                cards.append(c)
        ctx.tracer.record(
            TraceKind.TOOL_CALL,
            agent="deep_search",
            tool=conv,
            input=params,
            output={"cards": len(items), "injections_removed": resp.injections_removed},
        )
    by_source: dict[str, list[Any]] = {}
    for c in cards:
        by_source.setdefault(c.source, []).append(c)
    added = 0
    for source, cs in by_source.items():
        added += (await ctx.deps.index(IndexRequest(source=source, cards=cs))).added
    resp2 = await ctx.deps.search(SearchRequest(query=f"{idea.title}. {idea.text}", k=EVIDENCE_K))
    return {
        "added_cards": added,
        "evidence": [e.model_dump(mode="json") for e in resp2.items],
        "evidence_count": len(resp2.items),
    }


async def niche(ctx: Ctx, run: RunState) -> dict[str, Any]:
    if cache_hit(run):
        return {"skipped": "verdict cache hit"}
    idea = idea_of(run)
    req = NicheMatchRequest(text=f"{idea.title}. {idea.text}", k=1)

    async def compute() -> dict[str, Any]:
        try:
            resp = await ctx.deps.niche_match(req)
        except Exception as e:
            ctx.tracer.record(TraceKind.TOOL_CALL, agent="analyst", tool="match", error=str(e))
            return {"match": None}
        return {"match": resp.matches[0].model_dump(mode="json") if resp.matches else None}

    return await cached_step(ctx, run, "niche", req.model_dump(), compute)


async def score(ctx: Ctx, run: RunState) -> dict[str, Any]:
    if cache_hit(run):
        return {"skipped": "verdict cache hit"}
    evidence = evidence_of(run)
    match = run.state["niche"].get("match")
    req = ScoreRequest(
        run_id=run.run_id,
        idea=idea_of(run),
        profile=profile_of(run),
        evidence=evidence,
        niche=NicheMatch.model_validate(match) if match else None,
        budget_tokens=run.state["budget"]["budget_tokens"],
    )
    versions = run.state["cache_check"].get("versions", {})
    inputs = {"req": req.model_dump(mode="json", exclude={"run_id", "budget_tokens"}), "versions": versions}

    async def compute() -> dict[str, Any]:
        resp = await ctx.deps.score(req)
        parent = ctx.tracer.record(
            TraceKind.TOOL_CALL,
            agent="validators",
            tool="score",
            input={"n_evidence": len(evidence)},
            output={"scores": len(resp.scores), "abstained": [a.model_dump(mode="json") for a in resp.abstained]},
            cost_usd=resp.cost_usd,
        )
        for rec in resp.trace:
            data = rec.model_dump(
                exclude={"run_id", "step_id", "parent_step", "ts", "kind", "agent", "tool", "input", "output"}
            )
            ctx.tracer.record(
                rec.kind,
                agent=rec.agent,
                tool=rec.tool,
                input=rec.input,
                output=rec.output,
                parent_step=parent.step_id,
                **data,
            )
            await ctx.event(
                run,
                "agent",
                "score",
                {"agent": rec.agent, "model": rec.model, "error": rec.error},
                agent=rec.agent,
                cost_usd=rec.cost_usd,
            )
        out = resp.model_dump(mode="json", exclude={"trace"})
        out["_cost"] = resp.cost_usd
        out["_no_cache"] = bool(resp.fallback_scorers)  # degraded: let the next run try the model again
        return out

    return await cached_step(ctx, run, "score", inputs, compute)


async def challenge(ctx: Ctx, run: RunState) -> dict[str, Any]:
    if cache_hit(run):
        return {"skipped": "verdict cache hit"}
    idea = idea_of(run)
    evidence = evidence_of(run)

    async def compute() -> dict[str, Any]:
        sk = await ctx.deps.skeptic(SkepticRequest(run_id=run.run_id, idea=idea, evidence=evidence))
        await ctx.event(
            run,
            "agent",
            "challenge",
            {"agent": "skeptic", "objections": len(sk.objections), "model": sk.model},
            agent="skeptic",
        )
        if not sk.objections:
            return {"objections": [], "accepted": []}
        cr = await ctx.deps.challenge(
            ChallengeRequest(run_id=run.run_id, idea=idea, objections=sk.objections, evidence=evidence)
        )
        await ctx.event(
            run,
            "agent",
            "challenge",
            {"agent": "critic", "accepted": len(cr.accepted), "model": cr.model},
            agent="critic",
        )
        ctx.tracer.record(
            TraceKind.DECISION,
            agent="critic",
            tool="challenge",
            input=[o.model_dump(mode="json") for o in sk.objections],
            output=cr.model_dump(mode="json"),
        )
        return {
            "objections": [o.model_dump(mode="json") for o in sk.objections],
            "accepted": [o.model_dump(mode="json") for o in cr.accepted],
            "verdicts": [v.model_dump(mode="json") for v in cr.verdicts],
        }

    inputs = {
        "idea": idea.model_dump(mode="json"),
        "evidence": [e.evidence_id for e in evidence],
        "versions": run.state["cache_check"].get("versions", {}),
    }
    return await cached_step(ctx, run, "challenge", inputs, compute)


def verdict_request(run: RunState, idea: IdeaInput) -> VerdictRequest:
    """The M11 input for this run. Rebuilt from stored state, so a cached verdict can carry it too."""
    scored = ScoreResponse.model_validate(run.state["score"])
    accepted = [Objection.model_validate(o) for o in run.state.get("challenge", {}).get("accepted", [])]
    accepted += [Objection.model_validate(o) for o in run.state.get("student_challenges", [])]
    req = VerdictRequest(
        idea_id=idea.idea_id,
        version=idea.version,
        run_id=run.run_id,
        goal=profile_of(run).goal,
        scores=scored.scores,
        gate_inputs=scored.gate_inputs,
        rubrics_version=scored.rubrics_version,
        prompts_version=scored.prompts_version,
        accepted_objections=accepted,
    )
    return req


async def verdict(ctx: Ctx, run: RunState) -> dict[str, Any]:
    idea = idea_of(run)
    if cache_hit(run):
        v = Verdict.model_validate(run.state["cache_check"]["verdict"])
        ctx.tracer.record(
            TraceKind.DECISION,
            agent="verdict_engine",
            tool="verdict",
            input=run.state["cache_check"].get("verdict_request"),
            output=v.model_dump(mode="json"),
            cache_hit=True,
        )
        return v.model_copy(update={"run_id": run.run_id, "idea_id": idea.idea_id, "version": idea.version}).model_dump(
            mode="json"
        )
    req = verdict_request(run, idea)
    v = await ctx.deps.verdict(req)
    ctx.tracer.record(
        TraceKind.DECISION,
        agent="verdict_engine",
        tool="verdict",
        input=req.model_dump(mode="json"),
        output=v.model_dump(mode="json"),
    )
    return v.model_dump(mode="json")


async def save(ctx: Ctx, run: RunState) -> dict[str, Any]:
    v = Verdict.model_validate(run.state["verdict"])
    await ctx.store.save_verdict(run, v)
    # A verdict built on heuristic fallbacks (model timed out, rate-limited, failed) is not cached:
    # otherwise the degraded verdict would be served for a week after the model is back.
    degraded = (run.state.get("score") or {}).get("fallback_scorers") or []
    if not cache_hit(run) and not degraded:
        evidence = [e.model_dump(mode="json") for e in evidence_of(run)]
        await ctx.cache.set(
            run.state["cache_check"]["key"],
            {
                "verdict": run.state["verdict"],
                "evidence": evidence,
                "verdict_request": verdict_request(run, idea_of(run)).model_dump(mode="json"),
            },
            ctx.budgets.verdict_ttl_s,
        )
    ctx.tracer.record(
        TraceKind.DECISION,
        tool="save",
        output={"verdict": v.verdict.value, "cache_hit": cache_hit(run), "not_cached_degraded": degraded},
    )
    return {"saved": True, "verdict": v.verdict.value, "cache_hit": cache_hit(run)}


VALIDATE_STEPS = [
    Step("intake", intake),
    Step("clarify", clarify),
    Step("cache_check", cache_check),
    Step("retrieve", retrieve),
    Step("deep_search", deep_search),
    Step("niche", niche),
    Step("score", score),
    Step("challenge", challenge),
    Step("verdict", verdict),
    Step("save", save),
]
