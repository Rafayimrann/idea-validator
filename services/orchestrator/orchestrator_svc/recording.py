"""Record and replay (M13, Guide §7).

While a run executes, `RecordingDeps` wraps the real dependencies and writes every call (method,
full input, full output or error, latency) to the run's trace as `tool="deps.<method>"`.
`RecordingCache` does the same for cache hits (`tool="cache.hit"`).

`ReplayDeps` / `ReplayCache` read those records back and answer the same calls with the recorded
results, with no network, no model and no database. Each call's input is compared with the
recorded input; the first difference is reported as a divergence. With `recompute={"verdict"}` the
M11 engine runs live instead of being replayed, which shows whether a rule change would change an
old verdict."""

import json
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, TypeAdapter

from contracts import (
    ChallengeResponse,
    ClaimChallengeResponse,
    EvidenceItem,
    FetchResponse,
    Gap,
    IdeaProposal,
    IdeateResponse,
    IndexResponse,
    NicheMatchResponse,
    Question,
    ScoreResponse,
    SearchResponse,
    SkepticResponse,
    TraceKind,
    TraceRecord,
    Verdict,
)
from orchestrator_svc.cache import Cache
from orchestrator_svc.deps import Deps
from svc_common.tracing import Tracer

PREFIX = "deps."
CACHE_HIT = "cache.hit"

# return type of every Deps method, to turn recorded JSON back into objects
RETURNS: dict[str, Any] = {
    "search": SearchResponse,
    "index": IndexResponse,
    "chunks": list[EvidenceItem],
    "fetch": FetchResponse,
    "questions": list[Question],
    "score": ScoreResponse,
    "verdict": Verdict,
    "niche_match": NicheMatchResponse,
    "gaps": list[Gap],
    "ideate": IdeateResponse,
    "gap_analysis": IdeaProposal,
    "skeptic": SkepticResponse,
    "challenge": ChallengeResponse,
    "claim": ClaimChallengeResponse,
    "versions": dict[str, Any],
    "usage": dict[str, int],
}
METHODS = tuple(RETURNS)


def dump(x: Any) -> Any:
    if isinstance(x, BaseModel):
        return x.model_dump(mode="json")
    if isinstance(x, list | tuple):
        return [dump(i) for i in x]
    if isinstance(x, dict):
        return {k: dump(v) for k, v in x.items()}
    return x


def _call_input(args: tuple[Any, ...]) -> Any:
    return dump(args[0]) if len(args) == 1 else dump(list(args))


class RecordingDeps:
    """Deps that writes every call to the run's trace."""

    def __init__(self, inner: Deps, tracer: Tracer) -> None:
        self._inner = inner
        self._tracer = tracer

    def __getattr__(self, name: str) -> Any:
        target = getattr(self._inner, name)
        if name not in RETURNS:
            return target

        async def call(*args: Any) -> Any:
            start = time.perf_counter()
            try:
                out = await target(*args)
            except Exception as e:
                self._tracer.record(
                    TraceKind.TOOL_CALL,
                    agent="orchestrator",
                    tool=PREFIX + name,
                    input=_call_input(args),
                    error=f"{type(e).__name__}: {e}",
                    latency_ms=int((time.perf_counter() - start) * 1000),
                )
                raise
            self._tracer.record(
                TraceKind.TOOL_CALL,
                agent="orchestrator",
                tool=PREFIX + name,
                input=_call_input(args),
                output=dump(out),
                latency_ms=int((time.perf_counter() - start) * 1000),
            )
            return out

        return call


class RecordingCache:
    def __init__(self, inner: Cache, tracer: Tracer) -> None:
        self._inner = inner
        self._tracer = tracer

    async def get(self, key: str) -> Any | None:
        hit = await self._inner.get(key)
        if hit is not None:
            self._tracer.record(TraceKind.DECISION, tool=CACHE_HIT, input={"key": key}, output=hit, cache_hit=True)
        return hit

    async def set(self, key: str, value: Any, ttl_s: int) -> None:
        await self._inner.set(key, value, ttl_s)


# ------------------------------------------------------------------ replay


class ReplayMissError(RuntimeError):
    """The replayed run made a call the original run did not make."""


class RecordedError(RuntimeError):
    """The original call failed; the replay fails the same way so retries happen the same way."""


@dataclass
class Divergence:
    method: str
    index: int
    detail: str


@dataclass
class _Call:
    input: Any
    output: Any
    error: str | None


def _first_diff(a: Any, b: Any, path: str = "") -> str | None:
    if type(a) is not type(b):
        return f"{path or '.'}: {json.dumps(a, default=str)[:120]} != {json.dumps(b, default=str)[:120]}"
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                return f"{path}.{k}: present in only one call"
            d = _first_diff(a[k], b[k], f"{path}.{k}")
            if d:
                return d
        return None
    if isinstance(a, list):
        if len(a) != len(b):
            return f"{path}: {len(a)} items != {len(b)} items"
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            d = _first_diff(x, y, f"{path}[{i}]")
            if d:
                return d
        return None
    if a == b:
        return None
    return f"{path or '.'}: {json.dumps(a, default=str)[:120]} != {json.dumps(b, default=str)[:120]}"


@dataclass
class ReplayDeps:
    records: list[TraceRecord]
    live: Any = None  # object with live implementations for methods in `recompute`
    recompute: frozenset[str] = frozenset()
    queues: dict[str, deque[_Call]] = field(default_factory=dict)
    used: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    divergences: list[Divergence] = field(default_factory=list)
    recomputed: dict[str, list[Any]] = field(default_factory=lambda: defaultdict(list))

    def __post_init__(self) -> None:
        q: dict[str, deque[_Call]] = defaultdict(deque)
        for r in self.records:
            if r.tool and r.tool.startswith(PREFIX):
                q[r.tool[len(PREFIX) :]].append(_Call(r.input, r.output, r.error))
        self.queues = dict(q)

    def remaining(self) -> dict[str, int]:
        return {m: len(q) for m, q in self.queues.items() if q}

    def __getattr__(self, name: str) -> Any:
        if name not in RETURNS:
            raise AttributeError(name)

        async def call(*args: Any) -> Any:
            q = self.queues.get(name)
            if not q:
                raise ReplayMissError(f"the original run made no further '{name}' call")
            rec = q.popleft()
            idx = self.used[name]
            self.used[name] += 1
            diff = _first_diff(rec.input, _call_input(args))
            if diff:
                self.divergences.append(Divergence(name, idx, diff))
            if name in self.recompute and self.live is not None:
                out = await getattr(self.live, name)(*args)
                self.recomputed[name].append(dump(out))
                return out
            if rec.error:
                raise RecordedError(rec.error)
            return TypeAdapter(RETURNS[name]).validate_python(rec.output)

        return call


class ReplayCache:
    def __init__(self, records: list[TraceRecord]) -> None:
        self.hits = {
            r.input["key"]: r.output
            for r in records
            if r.tool == CACHE_HIT and isinstance(r.input, dict) and "key" in r.input
        }
        self.local: dict[str, Any] = {}

    async def get(self, key: str) -> Any | None:
        return self.hits.get(key, self.local.get(key))

    async def set(self, key: str, value: Any, ttl_s: int) -> None:
        self.local[key] = value
