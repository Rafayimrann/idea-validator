"""M9 scorers. Four scorers (demand, competition, feasibility, risk) each own their dimensions
(rubrics/index.yaml). Each score = computed features + model judgment, under a versioned rubric
and a versioned prompt, and must cite evidence ids that were really retrieved; otherwise the
scorer abstains on that dimension.

Backends (SCORER_BACKEND):
  heuristic  scores from the computed features alone (model "heuristic@v1"). Works offline,
             is the Phase 3 comparison baseline, and the fallback when a model fails.
  llm        the hosted model (Groq) via M5, one call per scorer, JSON mode. Invalid output is
             retried once, then that scorer falls back to the heuristic (logged in the trace).
  auto       llm when a model is configured, heuristic otherwise (the default).
  finetuned  the fine-tuned model via M10 /score, one call per dimension in the training format;
             M10 itself retries and falls back to the hosted model.

The four scorers run concurrently (asyncio.gather) with a timeout each.
"""

import asyncio
import json
import logging
import os
import time
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, Field, ValidationError

from contracts import (
    Abstention,
    Dimension,
    DimensionScore,
    EvidenceItem,
    IdeaInput,
    LLMResponse,
    ModelScoreRequest,
    ModelScoreResponse,
    Profile,
    Rubric,
    ScoreRequest,
    ScoreResponse,
    TraceKind,
    TraceRecord,
)
from svc_common.http import ServiceError, post_model
from svc_common.prompts import Registry, registry
from validators_svc.features import Features, compute
from validators_svc.rubrics import RubricSet, render_rubric

log = logging.getLogger("validators")
HEURISTIC_MODEL = "heuristic@v1"
SCORER_TIMEOUT_S = float(os.environ.get("SCORER_TIMEOUT_S", "90"))
D = Dimension
Result = DimensionScore | Abstention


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


class ScoreDraft(BaseModel):
    dimension: Dimension
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str]
    reason: str


class ScoreDrafts(BaseModel):
    scores: list[ScoreDraft]


# ------------------------------------------------------------------ heuristic backend


def _ids(items: list[EvidenceItem], n: int) -> list[str]:
    return [e.evidence_id for e in items[:n]]


def _step(value: float, table: list[tuple[float, float]], default: float) -> float:
    for threshold, score in table:
        if value >= threshold:
            return score
    return default


def heuristic_score(
    dim: Dimension, f: Features, evidence: list[EvidenceItem], profile: Profile, rubric_ref: str
) -> Result:
    """Map computed features onto the rubric scale. Confidence is kept low on purpose: these are
    rough signals, so the verdict's confidence reflects that."""
    by_sim = sorted(evidence, key=lambda e: e.score or 0, reverse=True)
    relevant = sorted(f.relevant, key=lambda e: e.score or 0, reverse=True)
    feats = f.as_dict()
    trend = f.trend_growth or 0.0
    if dim == D.DEMAND_PAIN:
        if not relevant:
            return Abstention(dimension=dim, reason="no relevant evidence of the problem")
        score = min(5.0, 1.0 + 0.5 * f.n_sources + 0.5 * max(0, f.n_platforms - 1) + (0.5 if trend > 0.04 else 0))
        why = f"{f.n_sources} sources on {f.n_platforms} platforms mention this problem space"
        if f.niche_status:
            why += f"; niche '{f.niche_name}' is {f.niche_status}"
        return _mk(dim, score, 0.5, _ids(relevant, 4), why, feats, rubric_ref)
    if not by_sim:
        return Abstention(dimension=dim, reason="no evidence retrieved")
    if dim == D.COMPETITION:
        score = _step(-f.competitor_count, [(0, 5.0), (-2, 4.0), (-5, 3.0), (-9, 2.0)], 1.0)
        if f.niche_status == "saturated":
            score = max(0.0, score - 0.5)
        comps = [e for e in by_sim if (e.score or 0) >= 0.7] or by_sim
        why = f"{f.competitor_count} similar products found in the knowledge base"
        return _mk(dim, score, 0.5, _ids(comps, 4), why, feats, rubric_ref)
    if dim == D.DIFFERENTIATION:
        score = round(max(0.0, min(5.0, (1 - f.max_similarity) / 0.5 * 5)) * 2) / 2
        why = f"closest existing product has similarity {f.max_similarity:.2f}"
        return _mk(dim, score, 0.4, _ids(by_sim, 3), why, feats, rubric_ref)
    if dim == D.FEASIBILITY:
        ratio = f.available_hours / f.estimated_hours if f.estimated_hours else 5.0
        score = _step(ratio, [(2.0, 5.0), (1.5, 4.0), (1.2, 3.5), (1.0, 3.0), (0.8, 2.0)], 1.0)
        if f.missing_skills:
            score = max(0.0, score - 0.5)
        why = f"about {f.estimated_hours:.0f} h needed of {f.available_hours:.0f} h available"
        if f.missing_skills:
            why += f"; missing skills: {', '.join(f.missing_skills)}"
        return _mk(dim, score, 0.6, _ids(by_sim, 2), why, feats, rubric_ref)
    if dim == D.RISK:
        score = 0.0 if f.risk_blockers else max(1.0, 5.0 - len(f.soft_risks))
        why = "; ".join(f.risk_blockers + f.soft_risks) or "no legal, privacy or platform concern found"
        return _mk(dim, score, 0.5, _ids(by_sim, 2), why, feats, rubric_ref)
    # learning
    score = min(5.0, 2.5 + 0.5 * len(f.interest_overlap) + 0.5 * len(f.missing_skills) + (0.5 if f.components else 0))
    why = (
        f"interests matched: {', '.join(f.interest_overlap) or 'none'}; "
        f"new skills: {', '.join(f.missing_skills) or 'none'}"
    )
    return _mk(dim, score, 0.4, _ids(by_sim, 2), why, feats, rubric_ref)


def _mk(
    dim: Dimension,
    score: float,
    conf: float,
    ids: list[str],
    reason: str,
    feats: dict[str, Any],
    rubric_ref: str,
    model: str = HEURISTIC_MODEL,
) -> DimensionScore:
    return DimensionScore(
        dimension=dim,
        score=score,
        confidence=conf,
        evidence_ids=ids,
        features=feats,
        reason=reason,
        rubric_version=rubric_ref,
        model=model,
    )


# ------------------------------------------------------------------ prompts (shared with the fine-tuning dataset)


def evidence_block(evidence: list[EvidenceItem]) -> str:
    return "\n".join(f"[{e.evidence_id}] ({e.source}) {e.card_name}: {e.quote}" for e in evidence)


def profile_block(profile: Profile) -> str:
    return profile.model_dump_json(exclude={"user_id", "version"})


def build_prompt(
    scorer: str,
    dims: list[Dimension],
    rubrics: RubricSet,
    idea: IdeaInput,
    profile: Profile,
    evidence: list[EvidenceItem],
    f: Features,
    reg: Registry | None = None,
) -> tuple[str, str, str]:
    """(system, user, prompt_id) for one scorer in llm mode."""
    p = (reg or registry()).get("scorer")
    system, user = p.render(
        scorer=scorer,
        dimensions=", ".join(d.value for d in dims),
        rubrics="\n\n".join(render_rubric(rubrics.rubrics[d]) for d in dims),
        features=json.dumps(f.as_dict(), indent=1),
        profile=profile_block(profile),
        title=idea.title,
        text=idea.text,
        evidence=evidence_block(evidence),
    )
    return system, user, p.id


def build_single_prompt(
    rubric: Rubric,
    idea: IdeaInput,
    profile: Profile,
    evidence: list[EvidenceItem],
    features: dict[str, Any],
    reg: Registry | None = None,
) -> tuple[str, str, str]:
    """(system, user, prompt_id) for ONE dimension: the format the fine-tuned model is trained on
    (jobs/finetune builds its dataset with this same function)."""
    p = (reg or registry()).get("scorer_single")
    system, user = p.render(
        dimension=rubric.dimension.value,
        rubric_ref=rubric.ref,
        anchors="\n".join(f"  {k}: {v}" for k, v in sorted(rubric.anchors.items(), reverse=True)),
        features=json.dumps({k: v for k, v in features.items() if v is not None}),
        profile=profile_block(profile),
        title=idea.title,
        text=idea.text,
        evidence=evidence_block(evidence),
    )
    return system, user, p.id


def output_schema(dims: list[Dimension]) -> dict[str, object]:
    item = {
        "type": "object",
        "properties": {
            "dimension": {"type": "string", "enum": [d.value for d in dims]},
            "score": {"type": "number"},
            "confidence": {"type": "number"},
            "evidence_ids": {"type": "array", "items": {"type": "string"}},
            "reason": {"type": "string"},
        },
        "required": ["dimension", "score", "confidence", "evidence_ids", "reason"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"scores": {"type": "array", "items": item}},
        "required": ["scores"],
        "additionalProperties": False,
    }


def parse_reply(text: str, dims: list[Dimension]) -> dict[Dimension, ScoreDraft]:
    """Validate the model's JSON against the contract. Raises ValueError when it is unusable."""
    try:
        drafts = ScoreDrafts.model_validate_json(text)
    except ValidationError as e:
        raise ValueError(f"invalid scorer output: {e.errors()[0]['msg']}") from e
    out = {d.dimension: d for d in drafts.scores if d.dimension in dims}
    missing = [d.value for d in dims if d not in out]
    if missing:
        raise ValueError(f"scorer output misses dimensions: {missing}")
    return out


# ------------------------------------------------------------------ the four scorers


class Validators:
    def __init__(
        self,
        rubrics: RubricSet,
        tools: LLM | None,
        backend: str = "auto",
        scorer_url: str | None = None,
        http: httpx.AsyncClient | None = None,
        reg: Registry | None = None,
    ) -> None:
        self.rubrics = rubrics
        self.tools = tools
        self.backend = backend
        self.scorer_url = (scorer_url or os.environ.get("SCORER_URL", "http://scorer:8000")).rstrip("/")
        self.http = http
        self.reg = reg or registry()

    async def score(self, req: ScoreRequest) -> ScoreResponse:
        f = compute(req.idea, req.profile, req.evidence, req.niche)
        valid_ids = {e.evidence_id for e in req.evidence}
        jobs = [self._timed(req, scorer, dims, f, valid_ids) for scorer, dims in self.rubrics.scorers.items()]
        outcomes = await asyncio.gather(*jobs)
        scores: list[DimensionScore] = []
        abstained: list[Abstention] = []
        trace: list[TraceRecord] = []
        fallback: list[str] = []
        for scorer, (results, records, fell_back) in zip(self.rubrics.scorers, outcomes, strict=True):
            trace.extend(records)
            if fell_back:
                fallback.append(scorer)
            for r in results.values():
                if isinstance(r, DimensionScore):
                    scores.append(r)
                else:
                    abstained.append(r)
        order = list(Dimension)
        scores.sort(key=lambda s: order.index(s.dimension))
        return ScoreResponse(
            scores=scores,
            abstained=abstained,
            gate_inputs=f.gate_inputs(),
            rubrics_version=self.rubrics.set_version,
            prompts_version=self.reg.set_version,
            cost_usd=round(sum(t.cost_usd for t in trace), 6),
            fallback_scorers=fallback,
            trace=trace,
        )

    @property
    def wants_model(self) -> bool:
        """True when this backend should score with a model (so the heuristic is a fallback, not the plan)."""
        return self.backend == "finetuned" or (self.backend in ("llm", "auto") and self.tools is not None)

    async def _timed(
        self, req: ScoreRequest, scorer: str, dims: list[Dimension], f: Features, valid_ids: set[str]
    ) -> tuple[dict[Dimension, Result], list[TraceRecord], bool]:
        """(results, trace records, fell back to the heuristic although a model was wanted)."""
        records: list[TraceRecord] = []
        results: dict[Dimension, Result] | None = None
        try:
            results = await asyncio.wait_for(self._run(req, scorer, dims, f, valid_ids, records), SCORER_TIMEOUT_S)
        except TimeoutError:
            log.warning("scorer %s timed out after %.0fs; using heuristic", scorer, SCORER_TIMEOUT_S)
            records.append(
                self._trace(
                    req.run_id, scorer, TraceKind.DECISION, {"timeout_s": SCORER_TIMEOUT_S}, None, error="timeout"
                )
            )
        fell_back = results is None and self.wants_model
        if results is None:
            results = {d: heuristic_score(d, f, req.evidence, req.profile, self.rubrics.rubrics[d].ref) for d in dims}
            records.append(
                self._trace(
                    req.run_id,
                    scorer,
                    TraceKind.DECISION,
                    {"backend": "heuristic"},
                    {d.value: _summary(r) for d, r in results.items()},
                )
            )
        return results, records, fell_back

    async def _run(
        self,
        req: ScoreRequest,
        scorer: str,
        dims: list[Dimension],
        f: Features,
        valid_ids: set[str],
        records: list[TraceRecord],
    ) -> dict[Dimension, Result] | None:
        if self.backend == "finetuned":
            return await self._finetuned(req, scorer, dims, f, valid_ids, records)
        if self.backend in ("llm", "auto") and self.tools is not None:
            return await self._llm(req, scorer, dims, f, valid_ids, records)
        return None

    async def _llm(
        self,
        req: ScoreRequest,
        scorer: str,
        dims: list[Dimension],
        f: Features,
        valid_ids: set[str],
        records: list[TraceRecord],
    ) -> dict[Dimension, Result] | None:
        assert self.tools is not None
        system, user, prompt_id = build_prompt(
            scorer, dims, self.rubrics, req.idea, req.profile, req.evidence, f, self.reg
        )
        for attempt in range(2):
            start = time.perf_counter()
            try:
                resp = await self.tools.llm(
                    system,
                    user,
                    json_schema=output_schema(dims),
                    max_tokens=1200,
                    run_id=req.run_id or None,
                    budget_tokens=req.budget_tokens,
                )
            except ServiceError as e:
                records.append(
                    self._trace(
                        req.run_id,
                        scorer,
                        TraceKind.LLM_CALL,
                        {"system": system, "user": user, "prompt": prompt_id},
                        None,
                        error=str(e),
                        latency_ms=int((time.perf_counter() - start) * 1000),
                        retries=attempt,
                    )
                )
                log.warning("scorer %s: model unavailable (%s); using heuristic", scorer, e)
                return None
            rec = self._trace(
                req.run_id,
                scorer,
                TraceKind.LLM_CALL,
                {"system": system, "user": user, "prompt": prompt_id},
                resp.text,
                tokens_in=resp.tokens_in,
                tokens_out=resp.tokens_out,
                cost_usd=resp.cost_usd,
                latency_ms=resp.latency_ms,
                model=resp.model,
                retries=attempt,
                cache_hit=resp.cache_hit,
            )
            try:
                drafts = parse_reply(resp.text, dims)
            except ValueError as e:
                rec.error = str(e)
                records.append(rec)
                continue
            records.append(rec)
            return {d: self._from_draft(drafts[d], d, valid_ids, f, resp.model) for d in dims}
        log.warning("scorer %s: invalid output twice; using heuristic", scorer)
        return None

    async def _finetuned(
        self,
        req: ScoreRequest,
        scorer: str,
        dims: list[Dimension],
        f: Features,
        valid_ids: set[str],
        records: list[TraceRecord],
    ) -> dict[Dimension, Result] | None:
        http = self.http or httpx.AsyncClient(timeout=SCORER_TIMEOUT_S)
        out: dict[Dimension, Result] = {}
        try:
            for d in dims:
                rubric = self.rubrics.rubrics[d]
                system, user, prompt_id = build_single_prompt(
                    rubric, req.idea, req.profile, req.evidence, f.as_dict(), self.reg
                )
                body = ModelScoreRequest(
                    run_id=req.run_id,
                    dimension=d,
                    rubric_ref=rubric.ref,
                    system=system,
                    user=user,
                    evidence_ids=sorted(valid_ids),
                )
                try:
                    r = await post_model(http, f"{self.scorer_url}/score", body, ModelScoreResponse, "scorer")
                except (ServiceError, httpx.HTTPError) as e:
                    records.append(
                        self._trace(
                            req.run_id,
                            scorer,
                            TraceKind.LLM_CALL,
                            {"prompt": prompt_id, "dimension": d.value},
                            None,
                            error=str(e),
                        )
                    )
                    return None
                records.append(
                    self._trace(
                        req.run_id,
                        scorer,
                        TraceKind.LLM_CALL,
                        {"prompt": prompt_id, "dimension": d.value, "user": user},
                        r.model_dump(),
                        model=r.model,
                        latency_ms=r.latency_ms,
                        retries=r.attempts - 1,
                        tokens_in=r.tokens_in,
                        tokens_out=r.tokens_out,
                        error="fell back to hosted model" if r.fallback_used else None,
                    )
                )
                draft = ScoreDraft(
                    dimension=d, score=r.score, confidence=r.confidence, evidence_ids=r.evidence_ids, reason=r.reason
                )
                out[d] = self._from_draft(draft, d, valid_ids, f, r.model)
        finally:
            if self.http is None:
                await http.aclose()
        return out

    def _from_draft(self, dr: ScoreDraft, d: Dimension, valid_ids: set[str], f: Features, model: str) -> Result:
        ids = resolve_ids(dr.evidence_ids, valid_ids)
        if not ids:
            return Abstention(dimension=d, reason="the scorer cited no evidence that was retrieved")
        return _mk(
            d,
            round(dr.score * 2) / 2,
            dr.confidence,
            ids,
            dr.reason,
            f.as_dict(),
            self.rubrics.rubrics[d].ref,
            model=model,
        )

    @staticmethod
    def _trace(run_id: str, scorer: str, kind: TraceKind, input: Any, output: Any, **kw: Any) -> TraceRecord:
        return TraceRecord(
            run_id=run_id,
            step_id=0,
            agent=f"{scorer}_scorer",
            kind=kind,
            input=input,
            output=output,
            ts=datetime.now(UTC),
            **kw,
        )


def resolve_ids(cited: list[str], valid_ids: set[str]) -> list[str]:
    """Keep only cited ids that were retrieved. A model sometimes cites the card ("card_x") instead of the
    retrieved chunk ("card_x#c0"), or keeps the brackets ("[card_x#c0]"): both point at real evidence, so
    they map to that card's first retrieved chunk. Anything else is dropped, never invented."""
    out: list[str] = []
    for raw in cited:
        i = raw.strip().strip("[]").strip()
        if i not in valid_ids:
            chunks = sorted(v for v in valid_ids if v.startswith(i + "#"))
            if not chunks:
                continue
            i = chunks[0]
        if i not in out:
            out.append(i)
    return out


def _summary(r: Result) -> dict[str, Any]:
    if isinstance(r, DimensionScore):
        return {"score": r.score, "confidence": r.confidence, "evidence_ids": r.evidence_ids}
    return {"abstained": r.reason}
