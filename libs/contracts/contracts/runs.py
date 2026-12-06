from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from contracts.agents import Objection
from contracts.cards import EvidenceItem
from contracts.enums import RunKind, RunStatus, Stability, VerdictLabel
from contracts.verdict import Verdict

# ------------------------------------------------------------------ clarifying questions (U5) and approvals (U4)


class QuestionOption(BaseModel):
    value: str
    label: str
    append_text: str = Field(description="Added to the idea text when chosen")
    estimated_hours: float
    feasibility_pass: bool


class Question(BaseModel):
    """Asked only when the answer could change the result (here: the feasibility gate flips)."""

    question_id: str
    text: str
    reason: str
    options: list[QuestionOption] = Field(min_length=2)


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_id: str
    value: str


class Approval(BaseModel):
    """An expensive step waiting for the student's yes or no (U4)."""

    step: str
    description: str
    estimated_tokens: int
    tokens_used: int
    budget_tokens: int


class Pending(BaseModel):
    kind: Literal["question", "approval"]
    questions: list[Question] = Field(default_factory=list)
    approval: Approval | None = None


class Budget(BaseModel):
    tokens_used: int = 0
    budget_tokens: int
    steps: int = 0
    max_steps: int
    pages_budget: int = 0


# ------------------------------------------------------------------ Discover results (U2)


class DiscoverIdea(BaseModel):
    rank: int
    idea_id: str
    title: str
    text: str
    niche: str | None = None
    verdict: VerdictLabel
    stability: Stability
    score: float | None
    reason: str
    gap_evidence_ids: list[str] = Field(default_factory=list)


class DebateRound(BaseModel):
    round: int
    proposed: list[str]
    defeated: dict[str, list[str]] = Field(default_factory=dict, description="title -> accepted objections")
    survived: list[str] = Field(default_factory=list)


class DiscoverResult(BaseModel):
    ideas: list[DiscoverIdea]
    rounds: list[DebateRound]
    niches: list[str] = Field(default_factory=list)


class Run(BaseModel):
    """Status of a Discover or Validate run (GET /runs/{id})."""

    run_id: str
    kind: RunKind
    status: RunStatus
    current_step: str | None = None
    idea_id: str | None = None
    version: int | None = None
    error: str | None = None
    cost_usd: float = 0.0
    created_at: datetime
    updated_at: datetime
    steps_done: list[str] = Field(default_factory=list)
    verdict: Verdict | None = None
    evidence: list[EvidenceItem] = Field(default_factory=list, description="Retrieved evidence, for citation links")
    pending: Pending | None = None
    budget: Budget | None = None
    cache_hit: bool = Field(default=False, description="The verdict came from the cache (same inputs and versions)")
    cached_steps: list[str] = Field(default_factory=list, description="Steps reused from the step cache")
    objections: list[Objection] = Field(default_factory=list, description="Objections the critic accepted")
    discover: DiscoverResult | None = None


EVENT_TYPES = r"^(status|step_started|step_finished|tool_call|llm_call|error|question|approval|cache_hit|agent|budget)$"


class RunEvent(BaseModel):
    """Live progress event, streamed to the UI over SSE (GET /runs/{id}/events)."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    seq: int
    type: str = Field(pattern=EVENT_TYPES)
    step: str | None = None
    agent: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    cost_usd: float = 0.0
    ts: datetime
