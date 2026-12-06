from pydantic import BaseModel, ConfigDict, Field

from contracts.agents import Objection
from contracts.enums import Dimension, GateStatus, Goal, Stability, VerdictLabel
from contracts.scoring import DimensionScore, GateInputs


class Thresholds(BaseModel):
    T_go: float = 70.0
    T_no: float = 50.0
    floor: float = 1.5


class GateResult(BaseModel):
    status: GateStatus
    detail: str = ""


class Gates(BaseModel):
    evidence: GateResult
    feasibility: GateResult
    risk: GateResult
    duplicate: GateResult


class Flip(BaseModel):
    """One sensitivity run that changed the verdict."""

    perturbation: str
    verdict: VerdictLabel
    score: float | None


class Sensitivity(BaseModel):
    runs: int
    flipped: int
    flips: list[Flip] = Field(default_factory=list)


class WhatIfChange(BaseModel):
    """A hypothetical change. `kind` is "score" (a dimension moves) or "hours" (more build hours)."""

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(pattern=r"^(score|hours)$")
    dimension: Dimension | None = None
    new_value: float = Field(ge=0)


class WhatIfSuggestion(BaseModel):
    change: str
    changes: list[WhatIfChange]
    new_score: float | None
    new_verdict: VerdictLabel
    new_stability: Stability


class Versions(BaseModel):
    engine: str
    rubrics: str = ""
    profile_weights: str = ""
    prompts: str = ""


class VerdictRequest(BaseModel):
    """M3 -> M11 POST /verdict."""

    model_config = ConfigDict(extra="forbid")

    idea_id: str
    version: int = Field(ge=1)
    run_id: str
    goal: Goal
    scores: list[DimensionScore]
    gate_inputs: GateInputs
    weights: dict[Dimension, float] | None = Field(
        default=None, description="Override the goal preset; must add to 100"
    )
    rubrics_version: str = ""
    accepted_objections: list[Objection] = Field(
        default_factory=list, description="Objections the critic accepted; M11 applies the §5.3 penalties"
    )
    prompts_version: str = ""


class WhatIfRequest(BaseModel):
    """M11 POST /whatif: recompute a verdict with hypothetical changes applied."""

    request: VerdictRequest
    changes: list[WhatIfChange] = Field(min_length=1)


class Verdict(BaseModel):
    """Output of M11 (Guide §2.3). Produced by deterministic code, never by a model."""

    idea_id: str
    version: int
    run_id: str
    verdict: VerdictLabel
    stability: Stability
    score: float | None = Field(description="Weighted 0..100; null when a gate decided first")
    confidence: float | None
    gates: Gates
    weights: dict[Dimension, float]
    thresholds: Thresholds
    scores: list[DimensionScore]
    missing_dimensions: list[Dimension] = Field(default_factory=list)
    penalties: dict[Dimension, float] = Field(
        default_factory=dict, description="Score points removed per dimension by accepted objections"
    )
    weakest_dimension: Dimension | None = None
    reasons: list[str] = Field(default_factory=list, description="Plain-language why, in order")
    what_would_make_go: list[WhatIfSuggestion] = Field(default_factory=list)
    sensitivity: Sensitivity
    versions: Versions
