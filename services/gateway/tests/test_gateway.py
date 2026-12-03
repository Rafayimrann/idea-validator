from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from gateway_svc.main import app
from ideadb.session import session_factory

pytestmark = pytest.mark.db

PROFILE = {
    "skills": ["python", "react"],
    "hours_per_week": 10,
    "weeks_available": 12,
    "team_size": 2,
    "compute": "laptop",
    "goal": "portfolio",
    "interests": ["finance"],
}
IDEA = {
    "title": "Student budget tracker",
    "text": "A web app that helps university students track spending and split rent.",
}


class FakeOrchestrator:
    def __init__(self) -> None:
        self.started: list[str] = []

    async def start(self, run_id: str) -> bool:
        self.started.append(run_id)
        return True


@pytest.fixture
async def client(db: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[httpx.AsyncClient]:
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    app.state.orchestrator = FakeOrchestrator()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def login(client: httpx.AsyncClient, email: str = "a@example.com") -> dict[str, str]:
    r = await client.post("/api/auth/register", json={"email": email, "password": "correct horse battery"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def test_register_login_and_duplicates(client: httpx.AsyncClient) -> None:
    await login(client)
    again = await client.post(
        "/api/auth/register", json={"email": "A@example.com", "password": "correct horse battery"}
    )
    assert again.status_code == 409
    ok = await client.post("/api/auth/login", json={"email": "a@example.com", "password": "correct horse battery"})
    assert ok.status_code == 200 and ok.json()["access_token"]
    bad = await client.post("/api/auth/login", json={"email": "a@example.com", "password": "wrong"})
    assert bad.status_code == 401


async def test_input_validation(client: httpx.AsyncClient) -> None:
    r = await client.post("/api/auth/register", json={"email": "not-an-email", "password": "short"})
    assert r.status_code == 422
    h = await login(client)
    r = await client.put("/api/profile", json=PROFILE | {"hours_per_week": 500}, headers=h)
    assert r.status_code == 422
    r = await client.put("/api/profile", json=PROFILE | {"unknown_field": 1}, headers=h)
    assert r.status_code == 422


async def test_auth_required(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/profile")).status_code == 401
    assert (await client.get("/api/profile", headers={"Authorization": "Bearer nonsense"})).status_code == 401


async def test_profile_is_stored_editable_and_versioned(client: httpx.AsyncClient) -> None:
    h = await login(client)
    assert (await client.get("/api/profile", headers=h)).status_code == 404
    p1 = (await client.put("/api/profile", json=PROFILE, headers=h)).json()
    assert p1["version"] == 1
    p2 = (await client.put("/api/profile", json=PROFILE | {"hours_per_week": 20}, headers=h)).json()
    assert p2["version"] == 2 and p2["hours_per_week"] == 20
    assert (await client.get("/api/profile", headers=h)).json() == p2


async def test_validate_needs_a_profile(client: httpx.AsyncClient) -> None:
    h = await login(client)
    r = await client.post("/api/validate", json=IDEA, headers=h)
    assert r.status_code == 404


async def test_validate_creates_a_queued_run_owned_by_the_user(client: httpx.AsyncClient) -> None:
    h = await login(client)
    await client.put("/api/profile", json=PROFILE, headers=h)
    r = await client.post("/api/validate", json=IDEA, headers=h)
    assert r.status_code == 202
    run_id = r.json()["run_id"]
    assert app.state.orchestrator.started == [run_id]
    run = (await client.get(f"/api/runs/{run_id}", headers=h)).json()
    assert run["status"] == "QUEUED" and run["version"] == 1 and run["verdict"] is None
    other = await login(client, "b@example.com")
    assert (await client.get(f"/api/runs/{run_id}", headers=other)).status_code == 404
    ideas = (await client.get("/api/ideas", headers=h)).json()
    assert [i["title"] for i in ideas] == [IDEA["title"]]


async def test_end_to_end_with_real_orchestrator_store(client: httpx.AsyncClient, tmp_path: Path) -> None:
    """U1 + U6 in one process: gateway -> orchestrator state machine (Postgres store, real M9
    heuristic scorers, real M11 engine, fake search) -> verdict readable through the API."""
    from orchestrator_svc.machine import ValidateMachine
    from orchestrator_svc.store import PgRunStore

    from .fakes import FakeDeps  # type: ignore[import-not-found]

    h = await login(client)
    await client.put("/api/profile", json=PROFILE, headers=h)
    run_id = (await client.post("/api/validate", json=IDEA, headers=h)).json()["run_id"]

    machine = ValidateMachine(FakeDeps(), PgRunStore(session_factory()), trace_dir=str(tmp_path))
    await machine.run(run_id)

    run = (await client.get(f"/api/runs/{run_id}", headers=h)).json()
    assert run["status"] == "SUCCEEDED", run["error"]
    v = run["verdict"]
    assert v["verdict"] in {"GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"}
    assert len(v["scores"]) == 6
    assert all(s["evidence_ids"] for s in v["scores"])
    cited = {i for s in v["scores"] for i in s["evidence_ids"]}
    assert cited <= {e["evidence_id"] for e in run["evidence"]}  # every citation resolves to a link
    events = (await client.get(f"/api/runs/{run_id}/events", headers=h)).json()
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert events[-1]["type"] == "status" and events[-1]["data"]["status"] == "SUCCEEDED"
    later = (await client.get(f"/api/runs/{run_id}/events?after=3", headers=h)).json()
    assert later[0]["seq"] == 4


async def test_probes(client: httpx.AsyncClient) -> None:
    assert (await client.get("/health")).status_code == 200
    assert (await client.get("/ready")).json()["ready"] is True
