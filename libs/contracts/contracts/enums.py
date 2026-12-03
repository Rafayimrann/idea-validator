"""Enumerations shared by every service. Values are the wire format: never rename one
without bumping the schema version and regenerating schemas/ and the UI types."""

from enum import StrEnum


class Dimension(StrEnum):
    DEMAND_PAIN = "demand_pain"
    COMPETITION = "competition"
    DIFFERENTIATION = "differentiation"
    FEASIBILITY = "feasibility"
    RISK = "risk"
    LEARNING = "learning"


ALL_DIMENSIONS: tuple[Dimension, ...] = tuple(Dimension)
# The floor (Description §5.3) applies to the first five dimensions only.
FLOOR_DIMENSIONS: tuple[Dimension, ...] = ALL_DIMENSIONS[:5]


class Goal(StrEnum):
    STARTUP = "startup"
    PORTFOLIO = "portfolio"
    COURSE_PROJECT = "course_project"


class Compute(StrEnum):
    LAPTOP = "laptop"
    FREE_GPU = "free_gpu"
    PAID = "paid"


class VerdictLabel(StrEnum):
    GO = "GO"
    PIVOT = "PIVOT"
    NO_GO = "NO-GO"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class Stability(StrEnum):
    STABLE = "STABLE"
    BORDERLINE = "BORDERLINE"


class GateStatus(StrEnum):
    PASS = "pass"  # noqa: S105 - a gate result, not a password
    FAIL = "fail"
    NOT_CHECKED = "not_checked"


class RunKind(StrEnum):
    VALIDATE = "validate"
    DISCOVER = "discover"


class RunStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    WAITING_FOR_ANSWER = "WAITING_FOR_ANSWER"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class TraceKind(StrEnum):
    TOOL_CALL = "tool_call"
    LLM_CALL = "llm_call"
    DECISION = "decision"


class IdeaSource(StrEnum):
    OWN = "own"
    GENERATED = "generated"
