from pydantic import BaseModel, ConfigDict, Field

from contracts.enums import Compute, Goal


class ProfileIn(BaseModel):
    """What the student edits (PUT /profile)."""

    model_config = ConfigDict(extra="forbid")

    skills: list[str] = Field(default_factory=list, max_length=50)
    hours_per_week: float = Field(ge=0, le=80)
    weeks_available: int = Field(ge=1, le=52)
    team_size: int = Field(ge=1, le=10)
    compute: Compute = Compute.LAPTOP
    goal: Goal
    interests: list[str] = Field(default_factory=list, max_length=50)


class Profile(ProfileIn):
    """Stored profile (Guide §2.1). `version` increases on every update and is part of cache keys."""

    user_id: str
    version: int = Field(ge=1, default=1)

    @property
    def available_hours(self) -> float:
        """Total build hours the team has. Formula recorded in docs/decisions/0002."""
        return self.hours_per_week * self.weeks_available * self.team_size
