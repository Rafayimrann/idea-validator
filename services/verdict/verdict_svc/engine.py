"""M11 Verdict Engine: turns six evidence-backed scores into a verdict by fixed rules.

Plain code, no LLM, no I/O: the same input always gives the same output (Description §5).

Decision order (Description Figure 4; order between gates recorded in docs/decisions/0003):
  1. Evidence gate     -> INSUFFICIENT_EVIDENCE
  2. Feasibility gate  -> NO-GO (hours gap stated)
  3. Risk gate         -> NO-GO (blocker named)
  4. Missing scores    -> INSUFFICIENT_EVIDENCE (a scorer abstained; the engine does not guess)
  5. Duplicate gate    -> NO-GO unless differentiation >= 3 (product named)
  6. Weighted score 0..100 and confidence; confidence < 0.5 -> INSUFFICIENT_EVIDENCE
  7. score >= T_go and no floor breach -> GO; score >= T_no -> PIVOT; else NO-GO
Then a sensitivity check (STABLE / BORDERLINE) and "what would make this GO".
"""

from collections import Counter
from dataclasses import dataclass, field, replace
from itertools import combinations

from contracts import (
    ALL_DIMENSIONS,
    FLOOR_DIMENSIONS,
    Dimension,
    DimensionScore,
    Flip,
    GateInputs,
    GateResult,
    Gates,
    GateStatus,
    Objection,
    Sensitivity,
    Stability,
    Verdict,
    VerdictLabel,
    VerdictRequest,
    Versions,
    WhatIfChange,
    WhatIfSuggestion,
)
from verdict_svc.config import EngineConfig, validate_weights

Weights = dict[Dimension, float]


@dataclass(frozen=True)
class ScorePoint:
    score: float
    confidence: float


@dataclass(frozen=True)
class Inputs:
    """The minimal state the decision depends on. Perturbations copy and modify it."""

    scores: dict[Dimension, ScorePoint]
    gate_inputs: GateInputs
    weights: Weights


@dataclass
class Outcome:
    verdict: VerdictLabel
    score: float | None = None
    confidence: float | None = None
    gates: dict[str, GateResult] = field(default_factory=dict)
    missing: list[Dimension] = field(default_factory=list)
    weakest: Dimension | None = None
    reasons: list[str] = field(default_factory=list)
    decided_by: str = "score"  # which step decided: a gate name, "missing", "confidence" or "score"


def _r2(x: float) -> float:
    """Round before every threshold comparison so float noise (69.99999) cannot flip a verdict."""
    return round(x + 0.0, 2)


def _not_checked(gates: dict[str, GateResult]) -> dict[str, GateResult]:
    for name in ("evidence", "feasibility", "risk", "duplicate"):
        gates.setdefault(name, GateResult(status=GateStatus.NOT_CHECKED))
    return gates


def weighted_score(scores: dict[Dimension, ScorePoint], weights: Weights) -> float:
    """Sum of weight x score scaled to 0..100. With weights adding to 100 this is sum / 5."""
    total_w = sum(weights.values())
    raw = sum(weights[d] * scores[d].score for d in ALL_DIMENSIONS)
    return _r2(raw / (5 * total_w) * 100)


def overall_confidence(scores: dict[Dimension, ScorePoint], n_sources: int, cfg: EngineConfig) -> float:
    mean_conf = sum(p.confidence for p in scores.values()) / len(scores)
    source_part = min(1.0, n_sources / cfg.confidence_source_cap)
    return round(cfg.confidence_mean_weight * mean_conf + cfg.confidence_source_weight * source_part, 3)


def weakest_dimension(
    scores: dict[Dimension, ScorePoint], weights: Weights, among: tuple[Dimension, ...] | list[Dimension]
) -> Dimension | None:
    """Lowest score; ties go to the heavier weight (bigger effect), then to dimension order."""
    candidates = [d for d in ALL_DIMENSIONS if d in among and d in scores]
    if not candidates:
        return None
    return min(candidates, key=lambda d: (scores[d].score, -weights[d], ALL_DIMENSIONS.index(d)))


def evaluate(inp: Inputs, cfg: EngineConfig) -> Outcome:
    """Run the decision flow once. Pure function."""
    gi = inp.gate_inputs
    gates: dict[str, GateResult] = {}
    t = cfg.thresholds

    # 1. Evidence gate
    if gi.n_sources < cfg.min_sources or gi.n_platforms < cfg.min_platforms:
        detail = (
            f"found {gi.n_sources} independent sources on {gi.n_platforms} platforms; "
            f"need at least {cfg.min_sources} sources on {cfg.min_platforms} platforms"
        )
        gates["evidence"] = GateResult(status=GateStatus.FAIL, detail=detail)
        return Outcome(
            VerdictLabel.INSUFFICIENT_EVIDENCE,
            gates=_not_checked(gates),
            reasons=[f"Evidence gate failed: {detail}."],
            decided_by="evidence",
        )
    gates["evidence"] = GateResult(
        status=GateStatus.PASS, detail=f"{gi.n_sources} sources on {gi.n_platforms} platforms"
    )

    # 2. Feasibility gate
    if gi.estimated_hours > gi.available_hours:
        gap = gi.estimated_hours - gi.available_hours
        detail = f"needs about {gi.estimated_hours:.0f} h, team has {gi.available_hours:.0f} h (short by {gap:.0f} h)"
        gates["feasibility"] = GateResult(status=GateStatus.FAIL, detail=detail)
        return Outcome(
            VerdictLabel.NO_GO,
            gates=_not_checked(gates),
            reasons=[f"Feasibility gate failed: {detail}."],
            decided_by="feasibility",
        )
    gates["feasibility"] = GateResult(
        status=GateStatus.PASS,
        detail=f"needs about {gi.estimated_hours:.0f} h of {gi.available_hours:.0f} h available",
    )

    # 3. Risk gate
    if gi.risk_blockers:
        detail = "blocker: " + "; ".join(gi.risk_blockers)
        gates["risk"] = GateResult(status=GateStatus.FAIL, detail=detail)
        return Outcome(
            VerdictLabel.NO_GO,
            gates=_not_checked(gates),
            reasons=[f"Risk gate failed: {detail}."],
            decided_by="risk",
        )
    gates["risk"] = GateResult(status=GateStatus.PASS, detail="no legal or safety blocker found")

    # 4. Missing scores: a scorer abstained. Do not guess.
    missing = [d for d in ALL_DIMENSIONS if d not in inp.scores]
    if missing:
        names = ", ".join(d.value for d in missing)
        return Outcome(
            VerdictLabel.INSUFFICIENT_EVIDENCE,
            gates=_not_checked(gates),
            missing=missing,
            reasons=[f"No evidence-backed score for: {names}. The engine does not guess missing scores."],
            decided_by="missing",
        )

    # 5. Duplicate gate
    diff = inp.scores[Dimension.DIFFERENTIATION].score
    if gi.duplicate_product and diff < cfg.duplicate_min_differentiation:
        detail = (
            f"'{gi.duplicate_product}' already does this for the same users "
            f"(differentiation {diff:g} < {cfg.duplicate_min_differentiation:g})"
        )
        gates["duplicate"] = GateResult(status=GateStatus.FAIL, detail=detail)
        return Outcome(
            VerdictLabel.NO_GO,
            gates=gates,
            reasons=[f"Duplicate gate failed: {detail}."],
            decided_by="duplicate",
        )
    gates["duplicate"] = GateResult(
        status=GateStatus.PASS,
        detail=(
            f"similar product '{gi.duplicate_product}' but differentiation {diff:g} is enough"
            if gi.duplicate_product
            else "no same-user clone found"
        ),
    )

    # 6. Score and confidence
    score = weighted_score(inp.scores, inp.weights)
    confidence = overall_confidence(inp.scores, gi.n_sources, cfg)
    if confidence < cfg.confidence_min:
        return Outcome(
            VerdictLabel.INSUFFICIENT_EVIDENCE,
            score=score,
            confidence=confidence,
            gates=gates,
            weakest=weakest_dimension(inp.scores, inp.weights, ALL_DIMENSIONS),
            reasons=[
                f"Overall confidence {confidence:.2f} is below {cfg.confidence_min:.2f}; "
                "the engine abstains instead of guessing."
            ],
            decided_by="confidence",
        )

    # 7. Thresholds
    breaches = [d for d in FLOOR_DIMENSIONS if inp.scores[d].score < t.floor]
    weakest = weakest_dimension(inp.scores, inp.weights, breaches or ALL_DIMENSIONS)
    reasons: list[str] = []
    if score >= t.T_go and not breaches:
        verdict = VerdictLabel.GO
        reasons.append(f"Score {score:.2f} >= T_go {t.T_go:g} and no dimension below the floor.")
    elif score >= t.T_no:
        verdict = VerdictLabel.PIVOT
        if breaches:
            names = ", ".join(f"{d.value} ({inp.scores[d].score:g})" for d in breaches)
            reasons.append(f"Below the floor of {t.floor:g}: {names}.")
        else:
            reasons.append(f"Score {score:.2f} is between T_no {t.T_no:g} and T_go {t.T_go:g}.")
        assert weakest is not None
        reasons.append(f"Weakest dimension: {weakest.value}.")
    else:
        verdict = VerdictLabel.NO_GO
        reasons.append(f"Score {score:.2f} is below T_no {t.T_no:g}.")
    return Outcome(verdict, score, confidence, gates, [], weakest, reasons, "score")


# ---------------------------------------------------------------- sensitivity


def shift_weight(weights: Weights, dim: Dimension, factor: float) -> Weights:
    """Move one weight by `factor` (e.g. 0.8) and share the difference among the others in
    proportion, so the total is unchanged (Description §5.4 step 2)."""
    total = sum(weights.values())
    new_w = weights[dim] * factor
    rest_old = total - weights[dim]
    rest_new = total - new_w
    out = {d: (w * rest_new / rest_old if rest_old else 0.0) for d, w in weights.items() if d != dim}
    out[dim] = new_w
    return out


def least_confident(scores: dict[Dimension, ScorePoint]) -> Dimension | None:
    if not scores:
        return None
    return min(scores, key=lambda d: (scores[d].confidence, ALL_DIMENSIONS.index(d)))


def perturbations(inp: Inputs, cfg: EngineConfig) -> list[tuple[str, Inputs]]:
    runs: list[tuple[str, Inputs]] = []
    pct = round(cfg.weight_delta * 100)
    for d in ALL_DIMENSIONS:
        for sign in (-1, +1):
            w = shift_weight(inp.weights, d, 1 + sign * cfg.weight_delta)
            runs.append((f"weight {d.value} {'+' if sign > 0 else '-'}{pct}%", replace(inp, weights=w)))
    lc = least_confident(inp.scores)
    if lc is not None:
        for sign in (-1, +1):
            new = min(5.0, max(0.0, inp.scores[lc].score + sign * cfg.score_delta))
            scores = dict(inp.scores)
            scores[lc] = ScorePoint(new, inp.scores[lc].confidence)
            label = f"{lc.value} score {'+' if sign > 0 else '-'}{cfg.score_delta:g} (least confident)"
            runs.append((label, replace(inp, scores=scores)))
    return runs


def sensitivity(inp: Inputs, base: Outcome, cfg: EngineConfig) -> Sensitivity:
    runs = perturbations(inp, cfg)
    flips: list[Flip] = []
    for label, p in runs:
        o = evaluate(p, cfg)
        if o.verdict != base.verdict:
            flips.append(Flip(perturbation=label, verdict=o.verdict, score=o.score))
    return Sensitivity(runs=len(runs), flipped=len(flips), flips=flips)


# ---------------------------------------------------------------- what-if


def apply_changes(inp: Inputs, changes: list[WhatIfChange]) -> Inputs:
    scores = dict(inp.scores)
    gi = inp.gate_inputs
    for c in changes:
        if c.kind == "score":
            if c.dimension is None:
                raise ValueError("a score change needs a dimension")
            if c.dimension not in scores:
                raise ValueError(f"cannot change {c.dimension.value}: it has no score")
            if c.new_value > 5:
                raise ValueError("scores are 0..5")
            scores[c.dimension] = ScorePoint(c.new_value, scores[c.dimension].confidence)
        elif c.kind == "hours":
            gi = gi.model_copy(update={"available_hours": c.new_value})
    return Inputs(scores=scores, gate_inputs=gi, weights=inp.weights)


def _describe(changes: list[WhatIfChange], inp: Inputs) -> str:
    parts = []
    for c in changes:
        if c.kind == "hours":
            parts.append(
                f"have {c.new_value:.0f} build hours instead of {inp.gate_inputs.available_hours:.0f} "
                f"(or cut scope by {inp.gate_inputs.estimated_hours - inp.gate_inputs.available_hours:.0f} h)"
            )
        else:
            assert c.dimension is not None
            parts.append(f"raise {c.dimension.value} from {inp.scores[c.dimension].score:g} to {c.new_value:g}")
    text = " and ".join(parts)
    return text[0].upper() + text[1:]


def _reaches_target(inp: Inputs, cfg: EngineConfig, need_stable: bool) -> tuple[bool, Outcome, Stability]:
    o = evaluate(inp, cfg)
    if o.verdict != VerdictLabel.GO:
        return False, o, Stability.STABLE
    s = sensitivity(inp, o, cfg)
    stab = Stability.BORDERLINE if s.flipped else Stability.STABLE
    return (stab == Stability.STABLE) or not need_stable, o, stab


def what_would_make_go(
    inp: Inputs, base: Outcome, base_stability: Stability, cfg: EngineConfig
) -> list[WhatIfSuggestion]:
    """Smallest change that gives GO (or a stable GO when the base is a borderline GO).

    Searched: the hours gap when the feasibility gate fails, then single-dimension score
    increases in steps of `whatif.step`, then pairs up to `whatif.max_pair_delta` in total.
    Nothing is searched when the verdict is decided by missing evidence, a risk blocker or low
    confidence: no score change can honestly fix those, and the card explains why instead.
    """
    if base.verdict == VerdictLabel.GO and base_stability == Stability.STABLE:
        return []
    if base.decided_by in ("evidence", "missing", "risk", "confidence"):
        return []
    need_stable = base.verdict == VerdictLabel.GO
    step = cfg.whatif_step

    base_changes: list[WhatIfChange] = []
    if base.decided_by == "feasibility":
        base_changes.append(WhatIfChange(kind="hours", new_value=float(round(inp.gate_inputs.estimated_hours))))

    found: list[tuple[float, float, list[WhatIfChange], Outcome, Stability]] = []

    def try_changes(changes: list[WhatIfChange], delta: float) -> bool:
        ok, o, stab = _reaches_target(apply_changes(inp, changes), cfg, need_stable)
        if ok:
            found.append((delta, -(o.score or 0), changes, o, stab))
        return ok

    if base_changes and try_changes(base_changes, 0.0):
        pass
    else:
        for d in ALL_DIMENSIONS:
            cur = inp.scores[d].score
            k = 1
            while cur + k * step <= 5 + 1e-9:
                if try_changes(
                    [*base_changes, WhatIfChange(kind="score", dimension=d, new_value=_r2(cur + k * step))], k * step
                ):
                    break
                k += 1
        if not found:
            max_steps = round(cfg.whatif_max_pair_delta / step)
            best_total: int | None = None
            for d1, d2 in combinations(ALL_DIMENSIONS, 2):
                for total in range(2, max_steps + 1):
                    if best_total is not None and total > best_total:
                        break
                    hit = False
                    for k1 in range(1, total):
                        v1 = inp.scores[d1].score + k1 * step
                        v2 = inp.scores[d2].score + (total - k1) * step
                        if v1 > 5 + 1e-9 or v2 > 5 + 1e-9:
                            continue
                        changes = [
                            *base_changes,
                            WhatIfChange(kind="score", dimension=d1, new_value=_r2(v1)),
                            WhatIfChange(kind="score", dimension=d2, new_value=_r2(v2)),
                        ]
                        if try_changes(changes, total * step):
                            hit = True
                            break
                    if hit:
                        best_total = total if best_total is None else min(best_total, total)
                        break

    found.sort(key=lambda f: (f[0], f[1]))
    out: list[WhatIfSuggestion] = []
    for _, _, changes, o, stab in found[: cfg.whatif_max_suggestions]:
        out.append(
            WhatIfSuggestion(
                change=_describe(changes, inp),
                changes=changes,
                new_score=o.score,
                new_verdict=o.verdict,
                new_stability=stab,
            )
        )
    return out


# ---------------------------------------------------------------- entry points


def resolve_weights(req: VerdictRequest, cfg: EngineConfig) -> tuple[Weights, str]:
    if req.weights is not None:
        w = {Dimension(k): float(v) for k, v in req.weights.items()}
        validate_weights(w)
        return w, "custom"
    return dict(cfg.presets[req.goal]), f"{cfg.weights_version}:{req.goal.value}"


def to_inputs(req: VerdictRequest, cfg: EngineConfig) -> tuple[Inputs, str]:
    seen: set[Dimension] = set()
    for s in req.scores:
        if s.dimension in seen:
            raise ValueError(f"duplicate score for {s.dimension.value}")
        seen.add(s.dimension)
    weights, wv = resolve_weights(req, cfg)
    points = {s.dimension: ScorePoint(s.score, s.confidence) for s in req.scores}
    return Inputs(scores=points, gate_inputs=req.gate_inputs, weights=weights), wv


def apply_penalties(
    scores: list[DimensionScore], objections: list[Objection], cfg: EngineConfig
) -> tuple[list[DimensionScore], dict[Dimension, float]]:
    """Challenge penalties (Description §5.3): each objection the critic accepted lowers the matching
    score by 0.5, at most 1.0 per dimension, and its confidence by 0.1. Applied here, in code, so a
    model never adjusts a score directly."""
    counts = Counter(o.dimension for o in objections)
    out: list[DimensionScore] = []
    penalties: dict[Dimension, float] = {}
    for s in scores:
        n = counts.get(s.dimension, 0)
        if n:
            p = min(cfg.max_penalty, cfg.penalty_per_objection * n)
            penalties[s.dimension] = p
            s = s.model_copy(
                update={
                    "score": max(0.0, _r2(s.score - p)),
                    "confidence": max(0.0, round(s.confidence - cfg.confidence_penalty * n, 3)),
                }
            )
        out.append(s)
    return out, penalties


def _penalised(req: VerdictRequest, cfg: EngineConfig) -> tuple[VerdictRequest, dict[Dimension, float]]:
    scores, penalties = apply_penalties(req.scores, req.accepted_objections, cfg)
    return req.model_copy(update={"scores": scores}), penalties


def decide(req: VerdictRequest, cfg: EngineConfig) -> Verdict:
    req, penalties = _penalised(req, cfg)
    inp, weights_version = to_inputs(req, cfg)
    return _with_penalties(_build(req, req.scores, inp, weights_version, cfg), penalties)


def _with_penalties(v: Verdict, penalties: dict[Dimension, float]) -> Verdict:
    if not penalties:
        return v
    note = "Challenge: " + ", ".join(f"{d.value} -{p:g}" for d, p in penalties.items()) + " (objections accepted)."
    return v.model_copy(update={"penalties": penalties, "reasons": [*v.reasons, note]})


def decide_whatif(req: VerdictRequest, changes: list[WhatIfChange], cfg: EngineConfig) -> Verdict:
    """Recompute the verdict with hypothetical changes (scores keep their evidence and confidence)."""
    req, penalties = _penalised(req, cfg)
    inp, weights_version = to_inputs(req, cfg)
    changed = apply_changes(inp, changes)
    new_scores: list[DimensionScore] = []
    for s in req.scores:
        p = changed.scores[s.dimension]
        new_scores.append(s if p.score == s.score else s.model_copy(update={"score": p.score}))
    gi = changed.gate_inputs
    new_req = req.model_copy(update={"scores": new_scores, "gate_inputs": gi})
    return _with_penalties(_build(new_req, new_scores, changed, weights_version, cfg), penalties)


def _build(
    req: VerdictRequest, scores: list[DimensionScore], inp: Inputs, weights_version: str, cfg: EngineConfig
) -> Verdict:
    base = evaluate(inp, cfg)
    sens = sensitivity(inp, base, cfg)
    stability = Stability.BORDERLINE if sens.flipped else Stability.STABLE
    reasons = list(base.reasons)
    if stability == Stability.BORDERLINE:
        reasons.append("BORDERLINE: " + "; ".join(f"{f.perturbation} -> {f.verdict.value}" for f in sens.flips))
    whatif = what_would_make_go(inp, base, stability, cfg)
    return Verdict(
        idea_id=req.idea_id,
        version=req.version,
        run_id=req.run_id,
        verdict=base.verdict,
        stability=stability,
        score=base.score,
        confidence=base.confidence,
        gates=Gates(**base.gates),
        weights={d: round(inp.weights[d], 4) for d in ALL_DIMENSIONS},
        thresholds=cfg.thresholds,
        scores=scores,
        missing_dimensions=base.missing,
        weakest_dimension=base.weakest,
        reasons=reasons,
        what_would_make_go=whatif,
        sensitivity=sens,
        versions=Versions(
            engine=cfg.engine_version,
            rubrics=req.rubrics_version,
            profile_weights=weights_version,
            prompts=req.prompts_version,
        ),
    )
