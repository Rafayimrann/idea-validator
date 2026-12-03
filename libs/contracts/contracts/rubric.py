from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from contracts.enums import Dimension


class RubricExample(BaseModel):
    input: str
    expected: dict[str, Any]


class Rubric(BaseModel):
    """A versioned scoring rubric (Guide §10). Loaded from rubrics/<dimension>.yaml."""

    model_config = ConfigDict(extra="forbid")

    dimension: Dimension
    version: int = Field(ge=1)
    scale: str = "0-5"
    anchors: dict[int, str]
    features: list[str] = Field(default_factory=list)
    output_schema: str = "score, confidence, evidence_ids, reason"
    examples: list[RubricExample] = Field(default_factory=list)

    @field_validator("anchors")
    @classmethod
    def anchors_in_range(cls, v: dict[int, str]) -> dict[int, str]:
        if not v or any(k < 0 or k > 5 for k in v):
            raise ValueError("anchors must be keyed 0..5")
        return v

    @property
    def ref(self) -> str:
        """The id stored on every DimensionScore, e.g. demand_pain@v1."""
        return f"{self.dimension.value}@v{self.version}"
