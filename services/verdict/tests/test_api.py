from fastapi.testclient import TestClient

from verdict_svc.main import app

client = TestClient(app)


def body(**override: object) -> dict[str, object]:
    scores = {
        "demand_pain": 3.5,
        "competition": 2.0,
        "differentiation": 3.0,
        "feasibility": 4.0,
        "risk": 3.5,
        "learning": 4.5,
    }
    b: dict[str, object] = {
        "idea_id": "idea_1",
        "version": 1,
        "run_id": "run_1",
        "goal": "portfolio",
        "scores": [
            {
                "dimension": d,
                "score": s,
                "confidence": 0.8,
                "evidence_ids": ["card_abc123#c0"],
                "rubric_version": f"{d}@v1",
                "model": "t",
            }
            for d, s in scores.items()
        ],
        "gate_inputs": {"n_sources": 5, "n_platforms": 2, "estimated_hours": 100, "available_hours": 240},
    }
    b.update(override)
    return b


def test_probes() -> None:
    assert client.get("/health").status_code == 200
    assert client.get("/ready").json()["ready"] is True
    assert "http_requests_total" in client.get("/metrics").text


def test_verdict_endpoint() -> None:
    r = client.post("/verdict", json=body())
    assert r.status_code == 200
    data = r.json()
    assert data["verdict"] == "GO" and data["stability"] == "BORDERLINE" and data["score"] == 70.5


def test_whatif_endpoint() -> None:
    r = client.post(
        "/whatif",
        json={"request": body(), "changes": [{"kind": "score", "dimension": "competition", "new_value": 3.0}]},
    )
    assert r.status_code == 200
    assert r.json()["score"] == 73.5


def test_bad_weights_are_422() -> None:
    r = client.post("/verdict", json=body(weights={"demand_pain": 50}))
    assert r.status_code == 422


def test_score_without_evidence_is_rejected() -> None:
    b = body()
    b["scores"][0]["evidence_ids"] = []  # type: ignore[index]
    assert client.post("/verdict", json=b).status_code == 422
