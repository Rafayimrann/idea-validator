from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from contracts.cards import EVIDENCE_ID_PATTERN, EvidenceItem
from contracts.enums import Dimension
from contracts.profile import Profile
from contracts.trace import TraceRecord

EvidenceId = Annotated[str, Field(pattern=EVIDENCE_ID_PATTERN)]


class DimensionScore(BaseModel):
    """One dimension scored 0..5 by a scorer (Guide §2.2). No evidence ids -> the scorer abstains."""

    model_config = ConfigDict(extra="forbid")

    dimension: Dimension
    score: float = Field(ge=0, le=5)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[EvidenceId] = Field(min_length=1)
    features: dict[str, float | int | str | None] = Field(default_factory=dict)
    reason: str = ""
    rubric_version: str = Field(pattern=r"^[a-z_]+@v\d+$")
    model: str


class Abstention(BaseModel):
    """A scorer declined to score a dimension, usually because no evidence supported it."""

    dimension: Dimension
    reason: str


class GateInputs(BaseModel):
    """Numbers M11's hard gates need besides the six scores (Description §5.2).

    Computed in code by M9 from the evidence and the profile, never by a model.
    """

    model_config = ConfigDict(extra="forbid")

    n_sources: int = Field(ge=0, description="Independent sources (distinct cards), see DDR 0001")
    n_platforms: int = Field(ge=0, description="Distinct platforms among those sources")
    estimated_hours: float = Field(ge=0)
    available_hours: float = Field(ge=0)
    risk_blockers: list[str] = Field(default_factory=list)
    duplicate_product: str | None = None
    duplicate_evidence_id: str | None = None


class IdeaInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idea_id: str
    version: int = Field(ge=1)
    title: str = Field(min_length=3, max_length=200)
    text: str = Field(min_length=10, max_length=5000)


class ScoreRequest(BaseModel):
    """M3 -> M9: score one idea version for one student."""

    run_id: str
    idea: IdeaInput
    profile: Profile
    evidence: list[EvidenceItem]


class ScoreResponse(BaseModel):
    scores: list[DimensionScore]
    abstained: list[Abstention] = Field(default_factory=list)
    gate_inputs: GateInputs
    rubrics_version: str = ""
    cost_usd: float = 0.0
    trace: list[TraceRecord] = Field(
        default_factory=list, description="Model and tool calls made while scoring; M3 writes them to the run trace"
    )
