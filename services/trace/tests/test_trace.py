import os
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from contracts import TraceKind, TraceRecord
from trace_svc.main import summarise

NOW = datetime(2026, 11, 1, tzinfo=UTC)


def rec(step: int, agent: str = "orchestrator", **kw: object) -> TraceRecord:
    return TraceRecord(run_id="run_t", step_id=step, agent=agent, kind=TraceKind.TOOL_CALL, ts=NOW, **kw)  # type: ignore[arg-type]


def test_summary_totals_per_agent_and_tool() -> None:
    s = summarise(
        "run_t",
        [
            rec(1, "validators", tool="score", tokens_in=100, tokens_out=50, model="m1"),
            rec(2, "validators", tool="score", tokens_in=10, error="invalid JSON", retries=1),
            rec(3, "kb", tool="search", latency_ms=40, cache_hit=True),
        ],
    )
    assert s.total.records == 3 and s.total.tokens_in == 110 and s.total.errors == 1
    assert s.by_agent["validators"].retries == 1
    assert s.by_tool["search"].cache_hits == 1
    assert s.models == ["m1"] and "invalid JSON" in s.errors[0]


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs Postgres")
async def test_ingest_and_read_back(db: AsyncSession) -> None:
    from trace_svc.main import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        batch = [rec(i, tool=f"t{i}", input={"i": i}).model_dump(mode="json") for i in range(1, 4)]
        assert (await c.post("/trace", json=batch)).json() == {"stored": 3}
        assert (await c.post("/trace", json=rec(4, error="boom").model_dump(mode="json"))).status_code == 202
        got = (await c.get("/runs/run_t/trace")).json()
        assert [r["step_id"] for r in got] == [1, 2, 3, 4] and got[0]["input"] == {"i": 1}
        assert (await c.get("/runs/run_t/summary")).json()["total"]["errors"] == 1
        assert (await c.get("/runs/nope/summary")).status_code == 404
        assert (await c.get("/recent")).json()[0]["run_id"] == "run_t"
        assert (await c.post("/trace", json=[batch[0]] * 501)).status_code == 413
