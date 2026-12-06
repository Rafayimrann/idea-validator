from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import yaml

from agenticops import drift, labelled, tune
from agenticops.metrics import compare, markdown, score
from verdict_svc.config import EngineConfig


def row(i: int, label: str, verdict: str, **kw: Any) -> dict[str, Any]:
    return {"id": f"L{i}", "label": label, "verdict": verdict, "latency_s": 2.0, "tokens": 100, **kw}


def test_score_counts_false_gos_separately() -> None:
    m = score(
        [
            row(1, "GO", "GO"),
            row(2, "NO-GO", "GO"),
            row(3, "PIVOT", "PIVOT"),
            row(4, "GO", "INSUFFICIENT_EVIDENCE"),
            {"id": "L5", "label": "GO", "error": "boom"},
        ]
    )
    assert m["n"] == 4 and m["failed"] == 1 and m["accuracy"] == 0.5
    assert m["false_go"] == 1 and m["false_go_ids"] == ["L2"] and m["missed_go"] == 1 and m["abstained"] == 1
    assert m["confusion"]["NO-GO"]["GO"] == 1
    assert "false GOs: 1" in markdown("t", m)


def test_baseline_gate() -> None:
    base = {"accuracy": 0.7, "false_go": 1, "n": 40, "failed": 0}
    assert compare({"accuracy": 0.68, "false_go": 1, "n": 40, "failed": 0}, base) == []
    problems = compare({"accuracy": 0.6, "false_go": 2, "n": 30, "failed": 10}, base)
    assert len(problems) == 3


def test_labelled_set_loads_and_validates(tmp_path: Path) -> None:
    ideas = labelled.load()
    assert len(ideas) >= 40 and len({i.id for i in ideas}) == len(ideas)
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump({"ideas": [{"id": "x", "title": "t", "text": "t", "profile": {}, "label": "MAYBE"}]}))
    with pytest.raises(ValueError):
        labelled.load(bad)


def test_agreement_kappa() -> None:
    mk = lambda a, b: labelled.LabelledIdea("i", "t", "x", {}, None, a, b)  # noqa: E731
    assert labelled.agreement([mk("GO", "GO"), mk("NO-GO", "NO-GO")])["kappa"] == 1.0
    assert labelled.agreement([mk("GO", "NO-GO"), mk("NO-GO", "GO")])["agreement"] == 0.0


def _request(demand: float, feas: float = 4.0) -> dict[str, Any]:
    scores = []
    for d, s in [
        ("demand_pain", demand),
        ("competition", 3.0),
        ("differentiation", 3.0),
        ("feasibility", feas),
        ("risk", 4.0),
        ("learning", 4.0),
    ]:
        scores.append(
            {
                "dimension": d,
                "score": s,
                "confidence": 0.8,
                "evidence_ids": ["card_abc123#c0"],
                "reason": "r",
                "rubric_version": f"{d}@v2",
                "model": "heuristic@v1",
            }
        )
    return {
        "idea_id": "i",
        "version": 1,
        "run_id": "r",
        "goal": "portfolio",
        "scores": scores,
        "gate_inputs": {"n_sources": 5, "n_platforms": 2, "estimated_hours": 50, "available_hours": 200},
        "rubrics_version": "r2",
    }


def test_tuning_finds_thresholds_that_remove_a_false_go() -> None:
    base = EngineConfig.load()
    rows = [
        {"id": "a", "label": "GO", "verdict_request": _request(5.0)},
        {"id": "b", "label": "PIVOT", "verdict_request": _request(4.0)},  # scores ~70: GO today, PIVOT by label
        {"id": "c", "label": "NO-GO", "verdict_request": _request(1.0, feas=1.0)},
    ]
    before = score(tune.redecide(rows, base))
    best, after = tune.search(rows, base, false_go_weight=2.0)
    assert after["false_go"] <= before["false_go"]
    assert after["accuracy"] >= before["accuracy"]
    assert set(best) == set(tune.GRID)


def test_psi_and_drift_checks() -> None:
    a = Counter({"hackernews": 50, "github": 50})
    assert drift.psi(a, a) == 0.0
    assert drift.level(drift.psi(a, Counter({"hackernews": 95, "github": 5}))) == "SHIFTED"
    assert drift.psi(Counter(), a) is None
    win = {
        "sources": a,
        "tags": a,
        "verdict_mix": Counter({"GO": 5}),
        "scorer_models": Counter({"llm": 10}),
        "score_mean": 70.0,
        "confidence_mean": 0.7,
        "dimension_means": {"risk": 3.0},
        "llm_error_rate": 0.0,
    }
    cur = dict(win, scorer_models=Counter({"heuristic@v1": 9, "llm": 1}), score_mean=60.0)
    out = drift.compare(win, cur)
    assert "score_mean" in out["drifted"] and "heuristic_fallback_share" in out["drifted"]
    assert "sources" not in out["drifted"]


def test_harness_refuses_a_baseline_scored_by_the_heuristic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agenticops import harness

    s = tmp_path / "set.yaml"
    s.write_text(
        "version: 1\nideas:\n- id: L01\n  title: Rent splitter\n  text: Split rent between flatmates fairly.\n"
        "  profile: {skills: [python], hours_per_week: 10, weeks_available: 12, team_size: 2, goal: portfolio}\n"
        "  label: GO\n"
    )

    async def fake_run_all(*a: object, **kw: object) -> list[dict[str, object]]:
        return [
            {
                "id": "L01",
                "label": "GO",
                "verdict": "GO",
                "models": ["heuristic@v1", "openai/gpt-oss-120b"],
                "latency_s": 1.0,
                "tokens": 10,
                "cost_usd": 0.0,
            }
        ]

    monkeypatch.setattr(harness, "run_all", fake_run_all)
    out = tmp_path / "out"
    args = ["--set", str(s), "--out", str(out), "--save-baseline"]
    assert harness.main(args) == 1 and not (out / "baseline.json").exists()
    report = next(out.glob("eval-*.md")).read_text()
    assert "scored (partly) by the offline heuristic" in report and "L01" in report
    assert harness.main([*args, "--allow-heuristic"]) == 0 and (out / "baseline.json").exists()


async def test_harness_logs_in_again_when_the_token_expires() -> None:
    import httpx

    from agenticops.harness import Gateway

    seen: list[str] = []

    def app(req: httpx.Request) -> httpx.Response:
        seen.append(f"{req.url.path} {req.headers.get('authorization', '')}")
        if req.url.path == "/api/auth/register":
            return httpx.Response(200, json={"access_token": "old"})
        if req.url.path == "/api/auth/login":
            return httpx.Response(200, json={"access_token": "new"})
        if req.headers.get("authorization") == "Bearer old":
            return httpx.Response(401, json={"detail": "not logged in"})
        return httpx.Response(200, json={"ok": True})

    gw = Gateway("http://gw", httpx.AsyncClient(transport=httpx.MockTransport(app)))
    await gw.account()
    assert await gw.call("GET", "/runs/r1") == {"ok": True}
    assert seen[1:] == ["/api/runs/r1 Bearer old", "/api/auth/login Bearer old", "/api/runs/r1 Bearer new"]
