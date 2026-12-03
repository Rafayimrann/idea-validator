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
    caller: str = Field(default="unknown", description="Which module asked, for traces and budgets")


class FetchResponse(BaseModel):
    url: str
    status: int
    content_type: str
    text: str
    from_cache: bool
    fetched_at: datetime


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
    caller: str = "unknown"


class LLMResponse(BaseModel):
    text: str
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    latency_ms: int
    stop_reason: str | None = None


# ---------- M6 internal ----------


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sources: list[str] = Field(default_factory=list)
    niches: list[str] = Field(default_factory=list)
    date_from: date | None = None
    date_to: date | None = None


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=2000)
    k: int = Field(default=10, ge=1, le=50)
    filters: SearchFilters = Field(default_factory=SearchFilters)


class SearchResponse(BaseModel):
    items: list[EvidenceItem]
    embed_model: str


class IndexRequest(BaseModel):
    """M6i -> M6: add cards. Idempotent: a URL already stored with the same content is skipped."""

    source: str
    cards: list[IdeaCard] = Field(max_length=500)


class IndexResponse(BaseModel):
    added: int
    updated: int
    skipped: int
    chunks: int
