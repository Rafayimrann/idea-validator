"""Request and response bodies for public (M1) and internal (M5, M6) endpoints."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from contracts.cards import EvidenceItem, IdeaCard
from contracts.enums import IdeaSource

# ---------- M1 public ----------


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - not a secret
    expires_in: int


class ValidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=3, max_length=200)
    text: str = Field(min_length=10, max_length=5000)


class StartRunResponse(BaseModel):
    run_id: str
    idea_id: str
    version: int


class IdeaSummary(BaseModel):
    idea_id: str
    title: str
    source: IdeaSource
    latest_version: int
    created_at: datetime


# ---------- M3 internal ----------


class StartRunRequest(BaseModel):
    run_id: str


# ---------- M5 internal ----------


class FetchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(pattern=r"^https://")
    params: dict[str, str] = Field(default_factory=dict)
    method: Literal["GET", "POST"] = "GET"
    json_body: dict[str, object] | None = Field(default=None, description="POST body (e.g. a GraphQL query)")
    caller: str = Field(default="unknown", description="Which module asked, for traces and budgets")
    run_id: str | None = Field(default=None, description="Counts this fetch against the run's page budget")
    budget_pages: int | None = Field(default=None, ge=0, description="Max pages this run may fetch")


class FetchResponse(BaseModel):
    url: str
    status: int
    content_type: str
    text: str
    from_cache: bool
    fetched_at: datetime
    injections_removed: int = Field(default=0, description="Instruction-like passages stripped by the sanitiser")


class LLMMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class LLMRequest(BaseModel):
    """Every hosted-model call goes through M5 (the only module with internet access)."""

    model_config = ConfigDict(extra="forbid")
    system: str
    messages: list[LLMMessage] = Field(min_length=1)
    max_tokens: int = Field(default=2000, ge=1, le=64000)
    json_schema: dict[str, object] | None = Field(
        default=None, description="When set, the reply must be JSON matching this schema"
    )
    temperature: float = Field(default=0.0, ge=0, le=2)
    caller: str = "unknown"
    run_id: str | None = Field(default=None, description="Counts tokens against the run's budget")
    budget_tokens: int | None = Field(default=None, ge=0, description="Max tokens this run may use")
    model: str | None = Field(default=None, description="Override the default model (e.g. a cheaper one)")


class LLMResponse(BaseModel):
    text: str
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: int
    stop_reason: str | None = None
    cache_hit: bool = False
    provider: str = ""


# ---------- M6 internal ----------


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sources: list[str] = Field(default_factory=list)
    niches: list[str] = Field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None


SearchMode = Literal["vector", "keyword", "hybrid", "hybrid_rerank"]


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=2000)
    k: int = Field(default=10, ge=1, le=50)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    mode: SearchMode = Field(
        default="hybrid_rerank",
        description="vector only, keyword only, both merged with RRF, or RRF then cross-encoder rerank",
    )


class SearchResponse(BaseModel):
    items: list[EvidenceItem]
    embed_model: str
    mode: str = "vector"
    reranker: str | None = None


class IndexRequest(BaseModel):
    """M6i -> M6: add cards. Idempotent: a URL already stored with the same content is skipped."""

    source: str
    cards: list[IdeaCard] = Field(max_length=500)


class IndexResponse(BaseModel):
    added: int
    updated: int
    skipped: int
    chunks: int


class EmbedRequest(BaseModel):
    """M6 POST /embed: the embedding model lives only in M6; other services ask it for vectors."""

    model_config = ConfigDict(extra="forbid")
    texts: list[str] = Field(min_length=1, max_length=64)
    kind: Literal["query", "passage"] = "query"


class EmbedResponse(BaseModel):
    vectors: list[list[float]]
    embed_model: str


# ---------- Phase 2/3 public API bodies ----------


class DiscoverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wish: str = Field(default="", max_length=300, description="A niche or topic, or empty for any")
    n: int = Field(default=4, ge=1, le=6)


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answers: list["AnswerItem"] = Field(min_length=1)


class AnswerItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_id: str
    value: str


class ApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approve: bool


class ChallengeClaimRequest(BaseModel):
    """U8: press "Challenge" on one dimension's claim of a version's verdict."""

    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    dimension: str


class WhatIfApplyRequest(BaseModel):
    """U7: apply one "what would make this GO" suggestion -> a new version, re-scored."""

    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    suggestion: int = Field(default=0, ge=0, description="Index into the verdict's what_would_make_go")
    note: str = Field(default="", max_length=1000, description="How the student will make the change")


class VersionSummary(BaseModel):
    version: int
    text: str
    created_at: datetime
    run_id: str | None
    status: str | None
    verdict: str | None
    stability: str | None
    score: float | None
    confidence: float | None


class IdeaDetail(BaseModel):
    idea_id: str
    title: str
    source: IdeaSource
    versions: list[VersionSummary]


class CompareRow(BaseModel):
    dimension: str
    a: float | None
    b: float | None


class CompareResponse(BaseModel):
    a: IdeaDetail
    b: IdeaDetail
    rows: list[CompareRow]
    a_verdict: str | None
    b_verdict: str | None


AnswerRequest.model_rebuild()
