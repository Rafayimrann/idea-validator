"""M8 Idea Generator agents. The debate itself (rounds, dropping defeated ideas) is run by M3.

Ideator      proposes ideas from gaps and niches that fit the student; each must cite gap evidence.
Gap Analyst  adds complaints and missing features to an idea, each citing evidence.
Skeptic      argues against an idea, one dimension per objection, citing evidence. The critic (M12)
             then keeps only the objections the evidence really supports.

Every agent uses the hosted model with a versioned prompt and a JSON reply, drops anything that
cites an id that was not in its input, and has a deterministic fallback for when no model is
available (marked model="heuristic@v1"), so Discover still works offline.
"""

import json
import logging
import re
import uuid
from typing import Any, Protocol

from pydantic import BaseModel, Field, ValidationError

from contracts import (
    Dimension,
    EvidenceItem,
    GapAnalysisRequest,
    IdeaProposal,
    IdeateRequest,
    IdeateResponse,
    LLMResponse,
    Objection,
    SkepticRequest,
    SkepticResponse,
)
from svc_common.prompts import Registry, registry

log = logging.getLogger("ideation")
HEURISTIC = "heuristic@v1"
_COMPLAINT = re.compile(
    r"\b(slow|expensive|pricey|missing|lacks?|wish|hate|frustrat\w*|annoying|clunky|no way to|can't|cannot|doesn't|"
    r"does not|broken|too complex|complicated|bloated)\b",
    re.IGNORECASE,
)


class LLM(Protocol):
    async def llm(
        self,
        system: str,
        user: str,
        json_schema: dict[str, object] | None = None,
        max_tokens: int = 2000,
        *,
        run_id: str | None = None,
        budget_tokens: int | None = None,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse: ...


def _pid() -> str:
    return "prop_" + uuid.uuid4().hex[:10]


def _evidence_block(evidence: list[EvidenceItem]) -> str:
    return "\n".join(f"[{e.evidence_id}] ({e.source}) {e.card_name}: {e.quote[:300]}" for e in evidence)


async def _ask(
    tools: LLM | None, system: str, user: str, schema: dict[str, object], run_id: str
) -> tuple[Any, str] | None:
    """One JSON call. None when there is no model or the reply is unusable (caller falls back)."""
    if tools is None:
        return None
    try:
        resp = await tools.llm(
            system, user, json_schema=schema, max_tokens=1500, run_id=run_id or None, temperature=0.3
        )
        return json.loads(resp.text), resp.model
    except ValueError as e:
        log.warning("agent reply was not JSON (%s); using the fallback", e)
    except Exception as e:
        log.warning("model unavailable (%s); using the fallback", e)
    return None


# ------------------------------------------------------------------ Ideator


class _IdeaDraft(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    text: str = Field(min_length=10, max_length=3000)
    niche_id: str | None = None
    gap_evidence_ids: list[str]


class _IdeaDrafts(BaseModel):
    ideas: list[_IdeaDraft]


IDEAS_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "ideas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "text": {"type": "string"},
                    "niche_id": {"type": "string"},
                    "gap_evidence_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["title", "text", "gap_evidence_ids"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["ideas"],
    "additionalProperties": False,
}


def allowed_ids(req: IdeateRequest) -> set[str]:
    return {e.evidence_id for e in req.evidence} | {i for g in req.gaps for i in g.evidence_ids}


async def ideate(req: IdeateRequest, tools: LLM | None, reg: Registry | None = None) -> IdeateResponse:
    p = (reg or registry()).get("ideator")
    ok_ids = allowed_ids(req)
    system, user = p.render(
        n=req.n,
        profile=req.profile.model_dump_json(exclude={"user_id", "version"}),
        hours=int(req.profile.available_hours),
        wish=req.wish or "(none: any niche that fits)",
        niches="\n".join(
            f"- {m.niche.id}: {m.niche.name} ({m.niche.status}, {m.niche.supply} products, {m.niche.demand} questions)"
            for m in req.niches
        )
        or "(none)",
        gaps="\n".join(f"- {g.niche_name}: {g.description} evidence={g.evidence_ids}" for g in req.gaps) or "(none)",
        rejected="\n".join(
            f"- {r.title}: {why}"
            for r, why in zip(req.rejected, req.rejected_reasons + [""] * len(req.rejected), strict=False)
        )
        or "(none)",
        evidence=_evidence_block(req.evidence),
    )
    got = await _ask(tools, system, user, IDEAS_SCHEMA, req.run_id)
    if got is not None:
        data, model = got
        try:
            drafts = _IdeaDrafts.model_validate(data).ideas
        except ValidationError as e:
            log.warning("ideator reply failed validation (%s); using the fallback", e.errors()[0]["msg"])
        else:
            rejected = {r.title.lower() for r in req.rejected}
            ideas = []
            for d in drafts:
                ids = [i for i in d.gap_evidence_ids if i in ok_ids]
                if not ids or d.title.lower() in rejected:
                    continue  # every idea must cite real gap evidence, and not repeat a defeated one
                ideas.append(
                    IdeaProposal(
                        proposal_id=_pid(),
                        title=d.title,
                        text=d.text,
                        niche_id=d.niche_id,
                        gap_evidence_ids=ids,
                        round=req.round,
                    )
                )
            if ideas:
                return IdeateResponse(ideas=ideas[: req.n], model=model)
    return IdeateResponse(ideas=fallback_ideas(req), model=HEURISTIC)


def fallback_ideas(req: IdeateRequest) -> list[IdeaProposal]:
    """Template ideas: one per gap (best first), then per rising niche, each citing its evidence."""
    rejected = {r.title.lower() for r in req.rejected}
    skills = ", ".join(req.profile.skills[:3]) or "your current skills"
    out: list[IdeaProposal] = []
    for g in req.gaps:
        asked = g.description.removeprefix("People ask: ").split(" | ")[0]
        title = f"{g.niche_name}: a focused tool for '{asked[:60]}'"
        if title.lower() in rejected:
            continue
        out.append(
            IdeaProposal(
                proposal_id=_pid(),
                title=title[:200],
                text=(
                    f"People in the {g.niche_name} niche keep asking: {asked}. Build a small, focused tool that "
                    f"answers exactly this, using {skills}, sized for {int(req.profile.available_hours)} hours."
                ),
                niche_id=g.niche_id,
                gap_evidence_ids=g.evidence_ids[:3],
                round=req.round,
            )
        )
    ev_ids = [e.evidence_id for e in req.evidence]
    for m in req.niches:
        if len(out) >= req.n or not ev_ids:
            break
        title = f"A simpler {m.niche.name.lower()} tool for students"
        if title.lower() in rejected:
            continue
        out.append(
            IdeaProposal(
                proposal_id=_pid(),
                title=title[:200],
                text=(
                    f"A lightweight take on {m.niche.name} ({m.niche.status} niche) aimed at students, "
                    f"built with {skills}."
                ),
                niche_id=m.niche.id,
                gap_evidence_ids=ev_ids[:2],
                round=req.round,
            )
        )
    return out[: req.n]


# ------------------------------------------------------------------ Gap Analyst


class _Item(BaseModel):
    text: str = Field(min_length=3, max_length=300)
    evidence_id: str


class _GapDraft(BaseModel):
    complaints: list[_Item] = Field(default_factory=list)
    missing_features: list[_Item] = Field(default_factory=list)


GAP_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        k: {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"text": {"type": "string"}, "evidence_id": {"type": "string"}},
                "required": ["text", "evidence_id"],
                "additionalProperties": False,
            },
        }
        for k in ("complaints", "missing_features")
    },
    "required": ["complaints", "missing_features"],
    "additionalProperties": False,
}


async def analyse_gaps(req: GapAnalysisRequest, tools: LLM | None, reg: Registry | None = None) -> IdeaProposal:
    p = (reg or registry()).get("gap_analyst")
    ok_ids = {e.evidence_id for e in req.evidence}
    system, user = p.render(title=req.idea.title, text=req.idea.text, evidence=_evidence_block(req.evidence))
    got = await _ask(tools, system, user, GAP_SCHEMA, req.run_id)
    if got is not None:
        try:
            d = _GapDraft.model_validate(got[0])
            complaints = [f"{i.text} [{i.evidence_id}]" for i in d.complaints if i.evidence_id in ok_ids]
            missing = [f"{i.text} [{i.evidence_id}]" for i in d.missing_features if i.evidence_id in ok_ids]
            return req.idea.model_copy(update={"complaints": complaints[:6], "missing_features": missing[:6]})
        except ValidationError as e:
            log.warning("gap analyst reply failed validation (%s); using the fallback", e.errors()[0]["msg"])
    complaints = []
    for item in req.evidence:
        m = _COMPLAINT.search(item.quote)
        if m:
            start = max(0, m.start() - 60)
            complaints.append(f"'{item.quote[start : m.end() + 60].strip()}' [{item.evidence_id}]")
    return req.idea.model_copy(update={"complaints": complaints[:4]})


# ------------------------------------------------------------------ Skeptic


class _ObjDraft(BaseModel):
    dimension: Dimension
    text: str = Field(min_length=5, max_length=1000)
    evidence_ids: list[str]


class _ObjDrafts(BaseModel):
    objections: list[_ObjDraft]


SKEPTIC_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "objections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "dimension": {"type": "string", "enum": [d.value for d in Dimension]},
                    "text": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["dimension", "text", "evidence_ids"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["objections"],
    "additionalProperties": False,
}


async def object_to(req: SkepticRequest, tools: LLM | None, reg: Registry | None = None) -> SkepticResponse:
    p = (reg or registry()).get("skeptic")
    ok_ids = {e.evidence_id for e in req.evidence}
    system, user = p.render(
        max_objections=req.max_objections,
        title=req.idea.title,
        text=req.idea.text,
        evidence=_evidence_block(req.evidence),
    )
    got = await _ask(tools, system, user, SKEPTIC_SCHEMA, req.run_id)
    if got is not None:
        try:
            drafts = _ObjDrafts.model_validate(got[0]).objections
            objections = [
                Objection(
                    objection_id=f"obj_{i}_{uuid.uuid4().hex[:6]}",
                    dimension=d.dimension,
                    text=d.text,
                    evidence_ids=[x for x in d.evidence_ids if x in ok_ids],
                )
                for i, d in enumerate(drafts[: req.max_objections])
            ]
            return SkepticResponse(objections=objections, model=got[1])
        except ValidationError as e:
            log.warning("skeptic reply failed validation (%s); using the fallback", e.errors()[0]["msg"])
    return SkepticResponse(objections=fallback_objections(req), model=HEURISTIC)


def fallback_objections(req: SkepticRequest) -> list[Objection]:
    """Evidence-only objections: a very similar existing product is a competition objection (and,
    if nearly identical, a differentiation objection). Quotes the product so the critic can check."""
    out: list[Objection] = []
    for e in sorted(req.evidence, key=lambda x: x.score or 0, reverse=True):
        sim = e.score or 0
        if sim < 0.75 or len(out) >= req.max_objections:
            break
        out.append(
            Objection(
                objection_id=f"obj_c_{e.card_id}",
                dimension=Dimension.COMPETITION,
                text=f"{e.card_name} already exists: {e.quote[:200]}",
                evidence_ids=[e.evidence_id],
            )
        )
        if sim >= 0.85 and len(out) < req.max_objections:
            out.append(
                Objection(
                    objection_id=f"obj_d_{e.card_id}",
                    dimension=Dimension.DIFFERENTIATION,
                    text=f"Nearly the same as {e.card_name}: {e.quote[:200]}",
                    evidence_ids=[e.evidence_id],
                )
            )
    return out
