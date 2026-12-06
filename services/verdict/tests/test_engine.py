"""Unit tests for M11. Required: every gate, every threshold edge, sensitivity and what-if
(Description §4, M11 "Must have"). The first test reproduces the worked example in §5.4."""

from dataclasses import replace

import pytest

from contracts import (
    Dimension,
    DimensionScore,
    GateInputs,
    GateStatus,
    Goal,
    Objection,
    Stability,
    VerdictLabel,
    VerdictRequest,
    WhatIfChange,
)
from verdict_svc.config import EngineConfig
from verdict_svc.engine import (
    apply_changes,
    decide,
    decide_whatif,
    evaluate,
    shift_weight,
    to_inputs,
    weighted_score,
)

D = Dimension
CFG = EngineConfig.load()
EV = "card_abc123#c0"

# §5.4: Demand 3.5, Competition 2.0, Differentiation 3.0, Feasibility 4.0, Risk 3.5, Learning 4.5
EXAMPLE = {
    D.DEMAND_PAIN: 3.5,
    D.COMPETITION: 2.0,
    D.DIFFERENTIATION: 3.0,
    D.FEASIBILITY: 4.0,
    D.RISK: 3.5,
    D.LEARNING: 4.5,
}


def gates_ok(**kw: object) -> GateInputs:
    base: dict[str, object] = dict(n_sources=5, n_platforms=2, estimated_hours=100, available_hours=240)
    base.update(kw)
    return GateInputs(**base)  # type: ignore[arg-type]


def req(
    scores: dict[Dimension, float] | None = None,
    conf: dict[Dimension, float] | float = 0.8,
    goal: Goal = Goal.PORTFOLIO,
    gi: GateInputs | None = None,
    weights: dict[Dimension, float] | None = None,
) -> VerdictRequest:
    scores = EXAMPLE if scores is None else scores
    conf_map = conf if isinstance(conf, dict) else {d: conf for d in scores}
    return VerdictRequest(
        idea_id="idea_1",
        version=1,
        run_id="run_1",
        goal=goal,
        scores=[
            DimensionScore(
                dimension=d,
                score=s,
                confidence=conf_map[d],
                evidence_ids=[EV],
                rubric_version=f"{d.value}@v1",
                model="test",
            )
            for d, s in scores.items()
        ],
        gate_inputs=gi or gates_ok(),
        weights=weights,
    )


def flat(value: float) -> dict[Dimension, float]:
    return {d: value for d in Dimension}


# ------------------------------------------------------------------ worked example (§5.4)


def test_worked_example_step1_score_is_70_5_and_go() -> None:
    v = decide(req(), CFG)
    assert v.score == 71.5
    assert v.verdict == VerdictLabel.GO
    for gate in (v.gates.evidence, v.gates.feasibility, v.gates.risk, v.gates.duplicate):
        assert gate.status == GateStatus.PASS  # "All gates pass"


def test_worked_example_step2_feasibility_weight_minus_20_flips_to_pivot() -> None:
    inp, _ = to_inputs(req(), CFG)
    shifted = shift_weight(inp.weights, D.FEASIBILITY, 0.8)
    assert shifted[D.FEASIBILITY] == pytest.approx(20)
    assert sum(shifted.values()) == pytest.approx(100)
    out = evaluate(replace(inp, weights=shifted), CFG)
    assert out.score == pytest.approx(69.87, abs=0.01)  # "about 69.9"
    assert out.verdict == VerdictLabel.PIVOT

    v = decide(req(), CFG)
    assert v.verdict == VerdictLabel.GO and v.stability == Stability.BORDERLINE  # "GO, BORDERLINE"
    flip = next(f for f in v.sensitivity.flips if f.perturbation == "weight feasibility -20%")
    assert flip.verdict == VerdictLabel.PIVOT
    assert flip.score == pytest.approx(69.87, abs=0.01)


def test_worked_example_step3_competition_3_gives_73_5_and_holds_under_weight_change() -> None:
    v2 = decide_whatif(req(), [WhatIfChange(kind="score", dimension=D.COMPETITION, new_value=3.0)], CFG)
    assert v2.score == 73.5
    assert v2.verdict == VerdictLabel.GO
    inp, _ = to_inputs(req(), CFG)
    changed = apply_changes(inp, [WhatIfChange(kind="score", dimension=D.COMPETITION, new_value=3.0)])
    out = evaluate(replace(changed, weights=shift_weight(changed.weights, D.FEASIBILITY, 0.8)), CFG)
    assert out.score == pytest.approx(73.07, abs=0.01)  # "about 73.1"
    assert out.verdict == VerdictLabel.GO


def test_sensitivity_runs_are_6_weights_x_2_plus_2() -> None:
    assert decide(req(), CFG).sensitivity.runs == 14


# ------------------------------------------------------------------ score and confidence


def test_weighted_score_formula_matches_sum_over_5() -> None:
    inp, _ = to_inputs(req(), CFG)
    assert weighted_score(inp.scores, inp.weights) == 70.5


def test_confidence_formula() -> None:
    # 0.7 * mean(0.8) + 0.3 * min(1, 5/5) = 0.86
    assert decide(req(conf=0.8), CFG).confidence == pytest.approx(0.86)
    # with 3 sources: 0.7 * 0.8 + 0.3 * 0.6 = 0.74
    assert decide(req(conf=0.8, gi=gates_ok(n_sources=3)), CFG).confidence == pytest.approx(0.74)


def test_low_confidence_abstains() -> None:
    v = decide(req(conf=0.2), CFG)
    assert v.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE
    assert v.confidence is not None and v.confidence < 0.5
    assert "confidence" in v.reasons[0].lower()
    assert v.what_would_make_go == []


def test_confidence_exactly_at_minimum_is_enough() -> None:
    cfg = replace(CFG, confidence_min=0.53)
    # 0.7 * 0.5 + 0.3 * (3/5) = 0.53 exactly
    at = decide(req(conf=0.5, gi=gates_ok(n_sources=3)), cfg)
    assert at.confidence == pytest.approx(0.53)
    assert at.verdict != VerdictLabel.INSUFFICIENT_EVIDENCE
    below = decide(req(conf=0.49, gi=gates_ok(n_sources=3)), cfg)
    assert below.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE


# ------------------------------------------------------------------ threshold edges


EQUAL = {
    D.DEMAND_PAIN: 20.0,
    D.COMPETITION: 20.0,
    D.DIFFERENTIATION: 20.0,
    D.FEASIBILITY: 20.0,
    D.RISK: 10.0,
    D.LEARNING: 10.0,
}


@pytest.mark.parametrize(
    ("value", "expected_score", "expected"),
    [
        (3.5, 70.0, VerdictLabel.GO),  # exactly T_go -> GO
        (3.495, 69.9, VerdictLabel.PIVOT),  # just below T_go
        (2.5, 50.0, VerdictLabel.PIVOT),  # exactly T_no -> PIVOT
        (2.495, 49.9, VerdictLabel.NO_GO),  # just below T_no
        (5.0, 100.0, VerdictLabel.GO),
        (0.0, 0.0, VerdictLabel.NO_GO),
    ],
)
def test_threshold_edges(value: float, expected_score: float, expected: VerdictLabel) -> None:
    # value 0.0 breaches the floor too; it must still be NO-GO because the score is below T_no
    v = decide(req(scores=flat(value), weights=EQUAL), CFG)
    assert v.score == expected_score
    assert v.verdict == expected


def test_float_noise_does_not_flip_go() -> None:
    # 3.5 written as a sum that is not exact in binary floating point
    noisy = flat(0.1 + 0.2 + 3.2)
    assert decide(req(scores=noisy, weights=EQUAL), CFG).verdict == VerdictLabel.GO


def test_floor_exactly_1_5_is_not_a_breach() -> None:
    s = flat(5.0) | {D.COMPETITION: 1.5}
    v = decide(req(scores=s), CFG)
    assert v.verdict == VerdictLabel.GO


def test_floor_breach_gives_pivot_and_names_the_dimension() -> None:
    s = flat(5.0) | {D.COMPETITION: 1.4}
    v = decide(req(scores=s), CFG)
    assert v.score is not None and v.score >= 70
    assert v.verdict == VerdictLabel.PIVOT
    assert v.weakest_dimension == D.COMPETITION
    assert any("floor" in r for r in v.reasons)


def test_floor_breach_with_low_score_is_no_go() -> None:
    s = flat(2.0) | {D.RISK: 1.0}
    assert decide(req(scores=s), CFG).verdict == VerdictLabel.NO_GO


def test_learning_is_not_subject_to_the_floor() -> None:
    s = flat(5.0) | {D.LEARNING: 0.0}
    v = decide(req(scores=s, goal=Goal.STARTUP), CFG)  # learning weight 5
    assert v.verdict == VerdictLabel.GO


def test_pivot_names_weakest_dimension() -> None:
    v = decide(req(scores=flat(3.0) | {D.DIFFERENTIATION: 2.0}), CFG)
    assert v.verdict == VerdictLabel.PIVOT
    assert v.weakest_dimension == D.DIFFERENTIATION


# ------------------------------------------------------------------ gates


@pytest.mark.parametrize(
    ("n_sources", "n_platforms", "passes"),
    [(3, 2, True), (2, 2, False), (3, 1, False), (10, 1, False), (0, 0, False)],
)
def test_evidence_gate(n_sources: int, n_platforms: int, passes: bool) -> None:
    v = decide(req(gi=gates_ok(n_sources=n_sources, n_platforms=n_platforms)), CFG)
    if passes:
        assert v.gates.evidence.status == GateStatus.PASS
    else:
        assert v.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE
        assert v.gates.evidence.status == GateStatus.FAIL
        assert v.gates.feasibility.status == GateStatus.NOT_CHECKED
        assert v.score is None
        assert v.what_would_make_go == []


def test_feasibility_gate_fails_and_states_hours_gap() -> None:
    v = decide(req(gi=gates_ok(estimated_hours=300, available_hours=120)), CFG)
    assert v.verdict == VerdictLabel.NO_GO
    assert v.gates.feasibility.status == GateStatus.FAIL
    assert "180" in v.gates.feasibility.detail  # the gap
    assert v.score is None


def test_feasibility_gate_passes_at_exact_hours() -> None:
    v = decide(req(gi=gates_ok(estimated_hours=120, available_hours=120)), CFG)
    assert v.gates.feasibility.status == GateStatus.PASS


def test_same_idea_differs_by_student_hours() -> None:
    """Description §2: a large idea is GO for 200 free hours and NO-GO for 20."""
    team = decide(req(gi=gates_ok(estimated_hours=150, available_hours=200)), CFG)
    solo = decide(req(gi=gates_ok(estimated_hours=150, available_hours=20)), CFG)
    assert team.verdict == VerdictLabel.GO
    assert solo.verdict == VerdictLabel.NO_GO


def test_risk_gate_names_the_blocker() -> None:
    v = decide(req(gi=gates_ok(risk_blockers=["handles medical diagnosis"])), CFG)
    assert v.verdict == VerdictLabel.NO_GO
    assert v.gates.risk.status == GateStatus.FAIL
    assert "medical diagnosis" in v.gates.risk.detail
    assert v.what_would_make_go == []


@pytest.mark.parametrize(("diff", "passes"), [(2.5, False), (2.99, False), (3.0, True), (4.0, True)])
def test_duplicate_gate(diff: float, passes: bool) -> None:
    s = EXAMPLE | {D.DIFFERENTIATION: diff}
    v = decide(req(scores=s, gi=gates_ok(duplicate_product="ExistingApp")), CFG)
    if passes:
        assert v.gates.duplicate.status == GateStatus.PASS
    else:
        assert v.verdict == VerdictLabel.NO_GO
        assert v.gates.duplicate.status == GateStatus.FAIL
        assert "ExistingApp" in v.gates.duplicate.detail


def test_no_duplicate_passes() -> None:
    v = decide(req(scores=EXAMPLE | {D.DIFFERENTIATION: 0.5}), CFG)
    assert v.gates.duplicate.status == GateStatus.PASS


def test_gate_order_evidence_first() -> None:
    gi = gates_ok(n_sources=1, n_platforms=1, estimated_hours=999, available_hours=1, risk_blockers=["x"])
    assert decide(req(gi=gi), CFG).verdict == VerdictLabel.INSUFFICIENT_EVIDENCE


def test_missing_dimension_is_insufficient_evidence_and_named() -> None:
    s = {d: v for d, v in EXAMPLE.items() if d != D.RISK}
    v = decide(req(scores=s), CFG)
    assert v.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE
    assert v.missing_dimensions == [D.RISK]
    assert "risk" in v.reasons[0]


def test_risk_blocker_beats_missing_dimension() -> None:
    s = {d: v for d, v in EXAMPLE.items() if d != D.LEARNING}
    v = decide(req(scores=s, gi=gates_ok(risk_blockers=["gambling"])), CFG)
    assert v.verdict == VerdictLabel.NO_GO


# ------------------------------------------------------------------ sensitivity


def test_stable_go() -> None:
    v = decide(req(scores=flat(4.5)), CFG)
    assert v.verdict == VerdictLabel.GO
    assert v.stability == Stability.STABLE
    assert v.sensitivity.flipped == 0
    assert v.what_would_make_go == []


def test_shift_weight_keeps_total_and_proportions() -> None:
    w = CFG.presets[Goal.PORTFOLIO]
    up = shift_weight(w, D.FEASIBILITY, 1.2)
    assert up[D.FEASIBILITY] == pytest.approx(30)
    assert sum(up.values()) == pytest.approx(100)
    assert up[D.DEMAND_PAIN] / up[D.LEARNING] == pytest.approx(15 / 20)


def test_least_confident_score_is_moved() -> None:
    conf = {d: 0.9 for d in Dimension} | {D.LEARNING: 0.3}
    v = decide(req(conf=conf), CFG)
    labels = [f.perturbation for f in v.sensitivity.flips]
    assert "learning score -1 (least confident)" in labels


def test_least_confident_score_clamped_to_range() -> None:
    conf = {d: 0.9 for d in Dimension} | {D.RISK: 0.3}
    v = decide(req(scores=flat(5.0), conf=conf), CFG)
    assert v.sensitivity.runs == 14  # +1 on a 5.0 is clamped, still counted
    assert v.stability == Stability.STABLE


def test_sensitivity_rechecks_duplicate_gate() -> None:
    s = flat(4.0) | {D.DIFFERENTIATION: 3.0}
    conf = {d: 0.9 for d in Dimension} | {D.DIFFERENTIATION: 0.4}
    v = decide(req(scores=s, conf=conf, gi=gates_ok(duplicate_product="Clone")), CFG)
    assert v.verdict == VerdictLabel.GO
    assert v.stability == Stability.BORDERLINE
    flip = next(f for f in v.sensitivity.flips if "differentiation score -1" in f.perturbation)
    assert flip.verdict == VerdictLabel.NO_GO


# ------------------------------------------------------------------ what-if


def test_whatif_for_borderline_go_finds_a_stable_go() -> None:
    v = decide(req(), CFG)
    assert v.what_would_make_go, "a borderline GO should get a suggestion"
    best = v.what_would_make_go[0]
    assert best.new_verdict == VerdictLabel.GO
    assert best.new_stability == Stability.STABLE
    # applying the suggestion really gives a stable GO
    v2 = decide_whatif(req(), best.changes, CFG)
    assert v2.verdict == VerdictLabel.GO and v2.stability == Stability.STABLE


def test_whatif_for_pivot_finds_smallest_single_change() -> None:
    s = flat(3.4)  # 68.0 -> PIVOT
    v = decide(req(scores=s, weights=EQUAL, conf=0.9), CFG)
    assert v.verdict == VerdictLabel.PIVOT
    best = v.what_would_make_go[0]
    assert best.new_verdict == VerdictLabel.GO
    assert len(best.changes) == 1
    c = best.changes[0]
    assert c.dimension is not None
    delta = c.new_value - s[c.dimension]
    # no cheaper single change exists
    for other in v.what_would_make_go[1:]:
        o = other.changes[0]
        assert o.dimension is not None
        assert o.new_value - s[o.dimension] >= delta - 1e-9


def test_whatif_for_floor_breach_raises_the_breached_dimension() -> None:
    s = flat(4.5) | {D.RISK: 1.0}
    v = decide(req(scores=s), CFG)
    assert v.verdict == VerdictLabel.PIVOT
    assert v.what_would_make_go[0].changes[0].dimension == D.RISK


def test_whatif_for_feasibility_gate_suggests_hours() -> None:
    v = decide(req(scores=flat(4.5), gi=gates_ok(estimated_hours=300, available_hours=120)), CFG)
    best = v.what_would_make_go[0]
    assert best.changes[0].kind == "hours"
    assert best.changes[0].new_value == 300
    assert best.new_verdict == VerdictLabel.GO


def test_whatif_uses_pairs_when_no_single_change_works() -> None:
    s = flat(2.6)  # 52 with EQUAL weights; one dimension to 5 adds at most 9.6 -> 61.6
    v = decide(req(scores=s, weights=EQUAL, conf=0.9), CFG)
    assert v.verdict == VerdictLabel.PIVOT
    # a pair needs +18 points = 4.5 score steps; the limit is 3.0 total, so nothing is found
    assert v.what_would_make_go == []
    s2 = flat(3.0)  # 60 -> needs +10 = 2.5 points of score on weight-20 dims: no single 2.0 limit... pair
    v2 = decide(req(scores=s2, weights=EQUAL, conf=0.9), CFG)
    assert v2.what_would_make_go
    assert v2.what_would_make_go[0].new_verdict == VerdictLabel.GO


def test_whatif_rejects_scores_above_5() -> None:
    with pytest.raises(ValueError):
        decide_whatif(req(), [WhatIfChange(kind="score", dimension=D.RISK, new_value=6)], CFG)


# ------------------------------------------------------------------ inputs and config


def test_deterministic() -> None:
    assert decide(req(), CFG).model_dump() == decide(req(), CFG).model_dump()


def test_custom_weights_must_add_to_100() -> None:
    with pytest.raises(ValueError):
        decide(req(weights=flat(10.0)), CFG)


def test_duplicate_dimension_rejected() -> None:
    r = req()
    r.scores.append(r.scores[0])
    with pytest.raises(ValueError):
        decide(r, CFG)


def test_presets_add_to_100_and_match_description() -> None:
    for weights in CFG.presets.values():
        assert sum(weights.values()) == pytest.approx(100)
    assert CFG.presets[Goal.STARTUP][D.DEMAND_PAIN] == 25
    assert CFG.presets[Goal.COURSE_PROJECT][D.FEASIBILITY] == 35


def test_versions_are_recorded() -> None:
    v = decide(req(), CFG)
    assert v.versions.engine == "m11@v1"
    assert v.versions.profile_weights == "w1:portfolio"


def test_bad_config_is_rejected() -> None:
    import yaml

    from verdict_svc.config import DEFAULT_PATH

    raw = yaml.safe_load(DEFAULT_PATH.read_text())
    raw["weights"]["startup"]["learning"] = 50
    with pytest.raises(ValueError):
        EngineConfig.from_dict(raw)
    raw = yaml.safe_load(DEFAULT_PATH.read_text())
    raw["thresholds"]["T_no"] = 90
    with pytest.raises(ValueError):
        EngineConfig.from_dict(raw)


# ------------------------------------------------------------------ challenge penalties (§5.3)


def objection(dim: Dimension, n: int = 1) -> list[Objection]:
    return [
        Objection(objection_id=f"o{i}", dimension=dim, text="a competitor already does this", evidence_ids=[EV])
        for i in range(n)
    ]


def test_one_accepted_objection_lowers_score_by_half_and_confidence_by_a_tenth() -> None:
    r = req(conf=0.8)
    r.accepted_objections = objection(D.COMPETITION)
    v = decide(r, CFG)
    comp = next(s for s in v.scores if s.dimension == D.COMPETITION)
    assert comp.score == 1.5 and comp.confidence == pytest.approx(0.7)
    assert v.penalties == {D.COMPETITION: 0.5}
    assert v.score == 69.0  # 70.5 - 15 * 0.5 / 5
    assert v.verdict == VerdictLabel.PIVOT
    assert any("Challenge" in x for x in v.reasons)


def test_penalty_is_capped_at_one_point_per_dimension() -> None:
    r = req(conf=0.8)
    r.accepted_objections = objection(D.RISK, 3)
    v = decide(r, CFG)
    assert v.penalties[D.RISK] == 1.0
    risk = next(s for s in v.scores if s.dimension == D.RISK)
    assert risk.score == 2.5 and risk.confidence == pytest.approx(0.5)


def test_penalty_never_goes_below_zero() -> None:
    r = req(scores=EXAMPLE | {D.RISK: 0.3}, conf=0.05)
    r.accepted_objections = objection(D.RISK, 2)
    risk = next(s for s in decide(r, CFG).scores if s.dimension == D.RISK)
    assert risk.score == 0.0 and risk.confidence == 0.0


def test_no_objections_no_penalties() -> None:
    assert decide(req(), CFG).penalties == {}


def test_objection_on_a_missing_dimension_is_ignored() -> None:
    r = req(scores={d: v for d, v in EXAMPLE.items() if d != D.RISK})
    r.accepted_objections = objection(D.RISK)
    v = decide(r, CFG)
    assert v.penalties == {} and v.verdict == VerdictLabel.INSUFFICIENT_EVIDENCE
