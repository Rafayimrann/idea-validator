"""Verdict tuning (Phase 3 step 3). Re-decides every labelled idea from the exact M11 input the
harness recorded (no services, no model) under a grid of thresholds, and reports the before/after
confusion matrices with false GOs counted separately.

    python -m agenticops.tune eval/results/eval-<stamp>.json [--false-go-weight 2] [--out eval/results]

The objective is accuracy minus a penalty per false GO (a false GO costs a student a semester).
With only ~40 ideas, tuned numbers overfit, so the report also gives a 5-fold cross-validated
accuracy: if it is not better than the current config, keep the current config. The chosen values
go into config/verdict.yaml (the verdict ConfigMap) by hand, with a new engine/weights version."""

import argparse
import itertools
import json
import random
from dataclasses import replace
from pathlib import Path
from typing import Any

from agenticops.metrics import markdown, score
from contracts import VerdictRequest
from verdict_svc.config import EngineConfig
from verdict_svc.engine import decide

GRID = {
    "T_go": [62.5, 65.0, 67.5, 70.0, 72.5, 75.0, 77.5],
    "T_no": [40.0, 42.5, 45.0, 47.5, 50.0, 52.5, 55.0],
    "floor": [1.0, 1.5, 2.0],
    "confidence_min": [0.4, 0.45, 0.5, 0.55, 0.6],
}


def configure(base: EngineConfig, p: dict[str, float]) -> EngineConfig:
    t = base.thresholds.model_copy(update={"T_go": p["T_go"], "T_no": p["T_no"], "floor": p["floor"]})
    return replace(base, thresholds=t, confidence_min=p["confidence_min"])


def current(base: EngineConfig) -> dict[str, float]:
    t = base.thresholds
    return {"T_go": t.T_go, "T_no": t.T_no, "floor": t.floor, "confidence_min": base.confidence_min}


def redecide(rows: list[dict[str, Any]], cfg: EngineConfig) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        v = decide(VerdictRequest.model_validate(r["verdict_request"]), cfg)
        out.append({"id": r["id"], "label": r["label"], "verdict": v.verdict.value})
    return out


def objective(m: dict[str, Any], false_go_weight: float) -> float:
    if not m["n"]:
        return float("-inf")
    return float(m["accuracy"] or 0) - false_go_weight * float(m["false_go"]) / float(m["n"])


def search(
    rows: list[dict[str, Any]], base: EngineConfig, false_go_weight: float
) -> tuple[dict[str, float], dict[str, Any]]:
    cur = current(base)
    best: tuple[float, float, dict[str, float], dict[str, Any]] | None = None
    for values in itertools.product(*GRID.values()):
        p = dict(zip(GRID, values, strict=True))
        if p["T_no"] >= p["T_go"]:
            continue
        m = score(redecide(rows, configure(base, p)))
        obj = objective(m, false_go_weight)
        distance = sum(abs(p[k] - cur[k]) / (max(GRID[k]) - min(GRID[k])) for k in GRID)  # prefer small moves
        if best is None or (obj, -distance) > (best[0], -best[1]):
            best = (obj, distance, p, m)
    assert best is not None
    return best[2], best[3]


def cross_validate(
    rows: list[dict[str, Any]], base: EngineConfig, false_go_weight: float, k: int = 5, seed: int = 7
) -> float | None:
    """Tune on k-1 folds, score on the held-out fold; returns mean held-out accuracy."""
    if len(rows) < k * 2:
        return None
    idx = list(range(len(rows)))
    random.Random(seed).shuffle(idx)  # noqa: S311 - reproducible folds, not security
    folds = [idx[i::k] for i in range(k)]
    correct = total = 0
    for f in folds:
        train = [rows[i] for i in idx if i not in f]
        test = [rows[i] for i in f]
        p, _ = search(train, base, false_go_weight)
        held = redecide(test, configure(base, p))
        correct += sum(h["label"] == h["verdict"] for h in held)
        total += len(held)
    return round(correct / total, 3) if total else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m agenticops.tune")
    ap.add_argument("results", help="an eval-<stamp>.json written by agenticops.harness")
    ap.add_argument("--false-go-weight", type=float, default=2.0)
    ap.add_argument("--out", default="eval/results")
    ap.add_argument("--config", default=None, help="verdict.yaml to start from (default: the repo's)")
    a = ap.parse_args(argv)

    doc = json.loads(Path(a.results).read_text(encoding="utf-8"))
    rows = [r for r in doc["results"] if r.get("label") and r.get("verdict_request")]
    if not rows:
        print("no results with both a label and a recorded verdict request")
        return 2
    base = EngineConfig.load(a.config)
    before = score(redecide(rows, base))
    best, after = search(rows, base, a.false_go_weight)
    cv_before = round(before["accuracy"] or 0, 3)
    cv_after = cross_validate(rows, base, a.false_go_weight)
    lines = [
        markdown("Before tuning (current config/verdict.yaml)", before),
        markdown("After tuning (best on this set)", after),
        "## Chosen values",
        "",
        "| parameter | current | tuned |",
        "|---|---|---|",
        *[f"| {k} | {current(base)[k]} | {best[k]} |" for k in GRID],
        "",
        f"5-fold cross-validated accuracy of the tuning procedure: {cv_after} (current config: {cv_before}).",
        "Adopt the tuned values only if the cross-validated accuracy beats the current config "
        "and false GOs do not go up.",
        "",
        "```yaml",
        "thresholds:",
        f"  T_go: {best['T_go']}",
        f"  T_no: {best['T_no']}",
        f"  floor: {best['floor']}",
        "confidence:",
        f"  min: {best['confidence_min']}",
        "```",
    ]
    text = "\n".join(lines) + "\n"
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    name = Path(a.results).stem.replace("eval-", "tuning-")
    (out / f"{name}.md").write_text(text, encoding="utf-8")
    (out / f"{name}.json").write_text(
        json.dumps({"before": before, "after": after, "best": best, "cv_accuracy": cv_after}, indent=2)
    )
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
