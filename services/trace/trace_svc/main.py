"""M13 trace service (Guide §7).

POST /trace                 one TraceRecord or a list of them (the shared Tracer ships batches here)
GET  /runs/{run_id}/trace   every record of a run, oldest first: what the UI's trace view and the
                            replay command read
GET  /runs/{run_id}/summary tokens, cost, latency, retries and errors per agent and per tool
GET  /recent                the last N runs with their totals (for the ops dashboard and drift checks)
"""

from collections import defaultdict
from typing import Any

from fastapi import HTTPException
from prometheus_client import Counter, Histogram
from pydantic import BaseModel, TypeAdapter
from sqlalchemy import func, select

from contracts import TraceRecord
from ideadb.models import TraceRow
from ideadb.session import db_ready, session_factory
from svc_common.app import create_app

RECORDS = Counter("trace_records_total", "Trace records received", ["agent", "kind"])
ERRORS = Counter("trace_errors_total", "Trace records that carry an error", ["agent", "tool"])
TOKENS = Counter("trace_tokens_total", "Tokens seen in traces", ["agent", "direction"])
STEP_LATENCY = Histogram(
    "trace_step_latency_seconds", "Latency of traced calls", ["agent"], buckets=(0.05, 0.2, 0.5, 1, 2, 5, 10, 30, 90)
)
MAX_BATCH = 500

app = create_app("trace", ready_check=db_ready)
_records = TypeAdapter(list[TraceRecord])


def _row(r: TraceRecord) -> TraceRow:
    return TraceRow(
        run_id=r.run_id[:80],
        step_id=r.step_id,
        parent_step=r.parent_step,
        agent=r.agent[:60],
        kind=r.kind.value,
        tool=(r.tool or None) and r.tool[:120],
        input=r.input,
        output=r.output,
        tokens_in=r.tokens_in,
        tokens_out=r.tokens_out,
        cost_usd=r.cost_usd,
        latency_ms=r.latency_ms,
        retries=r.retries,
        model=r.model,
        cache_hit=r.cache_hit,
        error=r.error,
        ts=r.ts,
    )


def _record(row: TraceRow) -> TraceRecord:
    return TraceRecord.model_validate(
        {
            "run_id": row.run_id,
            "step_id": row.step_id,
            "parent_step": row.parent_step,
            "agent": row.agent,
            "kind": row.kind,
            "tool": row.tool,
            "input": row.input,
            "output": row.output,
            "tokens_in": row.tokens_in,
            "tokens_out": row.tokens_out,
            "cost_usd": row.cost_usd,
            "latency_ms": row.latency_ms,
            "retries": row.retries,
            "model": row.model,
            "cache_hit": row.cache_hit,
            "error": row.error,
            "ts": row.ts,
        }
    )


@app.post("/trace", status_code=202)
async def ingest(body: TraceRecord | list[TraceRecord]) -> dict[str, int]:
    records = body if isinstance(body, list) else [body]
    if len(records) > MAX_BATCH:
        raise HTTPException(status_code=413, detail=f"at most {MAX_BATCH} records per request")
    async with session_factory()() as s:
        s.add_all([_row(r) for r in records])
        await s.commit()
    for r in records:
        RECORDS.labels(r.agent, r.kind.value).inc()
        if r.error:
            ERRORS.labels(r.agent, r.tool or "").inc()
        if r.tokens_in:
            TOKENS.labels(r.agent, "in").inc(r.tokens_in)
        if r.tokens_out:
            TOKENS.labels(r.agent, "out").inc(r.tokens_out)
        if r.latency_ms:
            STEP_LATENCY.labels(r.agent).observe(r.latency_ms / 1000)
    return {"stored": len(records)}


@app.get("/runs/{run_id}/trace", response_model=list[TraceRecord])
async def run_trace(run_id: str) -> list[TraceRecord]:
    async with session_factory()() as s:
        rows = (
            (await s.execute(select(TraceRow).where(TraceRow.run_id == run_id).order_by(TraceRow.ts, TraceRow.id)))
            .scalars()
            .all()
        )
    return [_record(r) for r in rows]


class Totals(BaseModel):
    records: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    retries: int = 0
    errors: int = 0
    cache_hits: int = 0


class Summary(BaseModel):
    run_id: str
    total: Totals
    by_agent: dict[str, Totals]
    by_tool: dict[str, Totals]
    errors: list[str]
    models: list[str]


def summarise(run_id: str, records: list[TraceRecord]) -> Summary:
    total = Totals()
    by_agent: dict[str, Totals] = defaultdict(Totals)
    by_tool: dict[str, Totals] = defaultdict(Totals)
    errors: list[str] = []
    models: set[str] = set()
    for r in records:
        for t in (total, by_agent[r.agent], by_tool[r.tool or r.kind.value]):
            t.records += 1
            t.tokens_in += r.tokens_in
            t.tokens_out += r.tokens_out
            t.cost_usd = round(t.cost_usd + r.cost_usd, 6)
            t.latency_ms += r.latency_ms
            t.retries += r.retries
            t.errors += 1 if r.error else 0
            t.cache_hits += 1 if r.cache_hit else 0
        if r.error:
            errors.append(f"{r.agent}/{r.tool}: {r.error}"[:300])
        if r.model:
            models.add(r.model)
    return Summary(
        run_id=run_id, total=total, by_agent=dict(by_agent), by_tool=dict(by_tool), errors=errors, models=sorted(models)
    )


@app.get("/runs/{run_id}/summary", response_model=Summary)
async def run_summary(run_id: str) -> Summary:
    records = await run_trace(run_id)
    if not records:
        raise HTTPException(status_code=404, detail="no trace for this run")
    return summarise(run_id, records)


@app.get("/recent")
async def recent(limit: int = 50) -> list[dict[str, Any]]:
    limit = max(1, min(limit, 500))
    async with session_factory()() as s:
        rows = await s.execute(
            select(
                TraceRow.run_id,
                func.count(),
                func.sum(TraceRow.tokens_in + TraceRow.tokens_out),
                func.sum(TraceRow.cost_usd),
                func.count(TraceRow.error),
                func.min(TraceRow.ts),
                func.max(TraceRow.ts),
            )
            .group_by(TraceRow.run_id)
            .order_by(func.max(TraceRow.ts).desc())
            .limit(limit)
        )
        return [
            {
                "run_id": r[0],
                "records": r[1],
                "tokens": int(r[2] or 0),
                "cost_usd": round(float(r[3] or 0), 6),
                "errors": r[4],
                "started": r[5].isoformat(),
                "finished": r[6].isoformat(),
            }
            for r in rows
        ]


def parse_batch(raw: bytes) -> list[TraceRecord]:
    """Used by tests and the replay command to read a JSON array of records."""
    return _records.validate_json(raw)
