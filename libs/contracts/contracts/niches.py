"""M7 Niche and Trend Analyst outputs."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from contracts.cards import EvidenceId

NicheStatus = Literal["rising", "flat", "saturated"]


class NicheMonth(BaseModel):
    month: date
    launches: int = Field(description="Products launched in this niche that month (supply)")
    mentions: int = Field(description="Problem posts / questions in this niche that month (demand)")
    share: float = Field(description="Niche launches / all launches that month")


class Niche(BaseModel):
    id: str
    name: str
    description: str = ""
    keywords: list[str] = Field(default_factory=list)
    size: int = Field(description="Cards in the niche")
    supply: int = Field(description="Launched products / repositories (competition)")
    demand: int = Field(description="Problem and question posts (demand signals)")
    trend_slope: float = Field(description="Relative monthly growth of the niche's share of launches")
    status: NicheStatus
    label_source: Literal["llm", "keywords"] = "keywords"
    months: list[NicheMonth] = Field(default_factory=list)
    example_cards: list[str] = Field(default_factory=list, description="Card ids")


class Gap(BaseModel):
    """A niche where people describe a problem more often than products address it."""

    id: str
    niche_id: str
    niche_name: str
    title: str
    description: str
    evidence_ids: list[EvidenceId] = Field(min_length=1)
    demand: int
    supply: int
    score: float


class NicheMatchRequest(BaseModel):
    text: str = Field(min_length=3, max_length=5000)
    k: int = Field(default=3, ge=1, le=20)


class NicheMatch(BaseModel):
    niche: Niche
    similarity: float


class NicheMatchResponse(BaseModel):
    matches: list[NicheMatch]
    build_id: str | None = None
