from datetime import datetime
from typing import Any

from pydantic import BaseModel

from contracts.enums import TraceKind


class TraceRecord(BaseModel):
    """One line in traces/<run_id>.jsonl (Guide §2.3). Full input/output so runs can be replayed."""

    run_id: str
    step_id: int
    parent_step: int | None = None
    agent: str
    kind: TraceKind
    tool: str | None = None
    input: Any = None
    output: Any = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    retries: int = 0
    model: str | None = None
    cache_hit: bool = False
    error: str | None = None
    ts: datetime
