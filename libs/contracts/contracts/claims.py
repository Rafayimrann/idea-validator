"""Claim checking (M12). Defined now so every service agrees on the shape; M12 arrives in Phase 2."""

from pydantic import BaseModel, Field

from contracts.scoring import EvidenceId


class Claim(BaseModel):
    claim_id: str
    text: str = Field(min_length=1)
    evidence_ids: list[EvidenceId] = Field(default_factory=list)


class CheckRequest(BaseModel):
    claims: list[Claim]


class CheckResult(BaseModel):
    claim_id: str
    supported: bool
    reason: str
    missing_ids: list[str] = Field(default_factory=list)


class CheckResponse(BaseModel):
    results: list[CheckResult]
