"""Contracts for the agent layer: M8 (Ideator, Gap Analyst, Skeptic) and M12 (Critic and guardrails)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from contracts.cards import EvidenceId, EvidenceItem
from contracts.enums import Dimension
from contracts.niches import Gap, NicheMatch
from contracts.profile import Profile
from contracts.scoring import DimensionScore, IdeaInput

# ------------------------------------------------------------------ objections and the critic (M12)


class Objection(BaseModel):
    """An argument against an idea on one dimension, which must cite evidence (from the Skeptic,
    or from a student pressing "Challenge")."""

    model_config = ConfigDict(extra="forbid")
    objection_id: str
    dimension: Dimension
    text: str = Field(min_length=5, max_length=1000)
    evidence_ids: list[EvidenceId] = Field(default_factory=list)


class ObjectionVerdict(BaseModel):
    objection_id: str
    accepted: bool
    reason: str


class ChallengeRequest(BaseModel):
    """M12 POST /challenge: keep only objections backed by real evidence."""

    run_id: str = ""
    idea: IdeaInput
    objections: list[Objection]
    evidence: list[EvidenceItem]


class ChallengeResponse(BaseModel):
    verdicts: list[ObjectionVerdict]
    accepted: list[Objection]
    model: str = ""


class ClaimChallengeRequest(BaseModel):
    """U8: the student presses "Challenge" on a score's claim. The critic re-checks it."""

    run_id: str = ""
    score: DimensionScore
    evidence: list[EvidenceItem]


class ClaimChallengeResponse(BaseModel):
    dimension: Dimension
    outcome: Literal["defended", "removed"]
    reason: str
    supporting_ids: list[str] = Field(default_factory=list)


class RailRequest(BaseModel):
    text: str = Field(max_length=20000)


class RailResponse(BaseModel):
    """Input rail for student text: instruction-like text is rejected before any agent sees it."""

    allowed: bool
    reasons: list[str] = Field(default_factory=list)


# ------------------------------------------------------------------ idea generation (M8)


class IdeaProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    proposal_id: str
    title: str = Field(min_length=3, max_length=200)
    text: str = Field(min_length=10, max_length=3000)
    niche_id: str | None = None
    gap_evidence_ids: list[EvidenceId] = Field(min_length=1, description="Every idea cites its gap evidence")
    complaints: list[str] = Field(default_factory=list, description="Added by the Gap Analyst")
    missing_features: list[str] = Field(default_factory=list, description="Added by the Gap Analyst")
    round: int = 1


class IdeateRequest(BaseModel):
    run_id: str = ""
    profile: Profile
    wish: str = Field(default="", max_length=500, description="Niche the student asked for, if any")
    niches: list[NicheMatch] = Field(default_factory=list)
    gaps: list[Gap] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    n: int = Field(default=4, ge=1, le=8)
    round: int = Field(default=1, ge=1, le=3)
    rejected: list[IdeaProposal] = Field(default_factory=list, description="Ideas the Skeptic defeated last round")
    rejected_reasons: list[str] = Field(default_factory=list)


class IdeateResponse(BaseModel):
    ideas: list[IdeaProposal]
    model: str = ""


class GapAnalysisRequest(BaseModel):
    run_id: str = ""
    idea: IdeaProposal
    evidence: list[EvidenceItem]


class SkepticRequest(BaseModel):
    run_id: str = ""
    idea: IdeaInput
    evidence: list[EvidenceItem]
    max_objections: int = Field(default=4, ge=1, le=8)


class SkepticResponse(BaseModel):
    objections: list[Objection]
    model: str = ""
