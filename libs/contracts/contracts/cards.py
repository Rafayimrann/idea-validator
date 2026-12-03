from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

CARD_ID_PATTERN = r"^card_[a-z0-9]{6,32}$"
EVIDENCE_ID_PATTERN = r"^card_[a-z0-9]{6,32}#c\d+$"


class IdeaCard(BaseModel):
    """A product, startup or idea found in a public source (Guide §2.1). Stored by M6."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=CARD_ID_PATTERN)
    name: str = Field(min_length=1, max_length=300)
    summary: str = Field(default="", max_length=1000)
    problem: str = Field(default="", max_length=2000)
    customer: str = Field(default="", max_length=500)
    niche_tags: list[str] = Field(default_factory=list)
    stage: str = "unknown"
    funding_usd: int | None = None
    source: str = Field(description="Platform the card came from, e.g. hackernews, github")
    url: HttpUrl
    published_at: date | None = None
    fetched_at: datetime
    text: str = Field(description="Cleaned text used for embeddings")


class EvidenceItem(BaseModel):
    """A chunk of a card, returned by M6 search (Guide §2.2). Every claim cites evidence_id."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(pattern=EVIDENCE_ID_PATTERN)
    card_id: str = Field(pattern=CARD_ID_PATTERN)
    card_name: str = ""
    quote: str
    source: str
    url: HttpUrl
    published_at: date | None = None
    retrieved_at: datetime
    score: float | None = Field(default=None, description="Retrieval similarity, higher is closer")
