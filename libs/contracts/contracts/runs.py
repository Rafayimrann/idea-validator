from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from contracts.cards import EvidenceItem
from contracts.enums import RunKind, RunStatus
from contracts.verdict import Verdict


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


class RunEvent(BaseModel):
    """Live progress event (SSE in Phase 2). Phase 1 stores them; the UI polls GET /runs/{id}."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    seq: int
    type: str = Field(pattern=r"^(status|step_started|step_finished|tool_call|llm_call|error)$")
    step: str | None = None
    agent: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    cost_usd: float = 0.0
    ts: datetime
