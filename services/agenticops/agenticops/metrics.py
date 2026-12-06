"""Scores for a harness run: confusion matrix, accuracy, false GOs (reported separately: a false GO
sends a student into a bad project, the most expensive mistake), abstentions, latency and tokens."""

from statistics import mean
from typing import Any

from agenticops.labelled import LABELS


def confusion(pairs: list[tuple[str, str]]) -> dict[str, dict[str, int]]:
    """rows = label (truth), columns = predicted verdict."""
    m = {t: dict.fromkeys(LABELS, 0) for t in LABELS}
    for truth, pred in pairs:
        m[truth][pred] += 1
    return m


def p95(xs: list[float]) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    return round(s[min(len(s) - 1, round(0.95 * (len(s) - 1)))], 2)


def score(results: list[dict[str, Any]]) -> dict[str, Any]:
    done = [r for r in results if r.get("verdict") and r.get("label")]
    failed = [r for r in results if not r.get("verdict")]
    pairs = [(r["label"], r["verdict"]) for r in done]
    n = len(pairs)
    correct = sum(t == p for t, p in pairs)
    false_go = [r["id"] for r in done if r["verdict"] == "GO" and r["label"] != "GO"]
    missed_go = [r["id"] for r in done if r["label"] == "GO" and r["verdict"] != "GO"]
    abstained = [r["id"] for r in done if r["verdict"] == "INSUFFICIENT_EVIDENCE"]
    per_class = {}
    for c in LABELS:
        tp = sum(t == c and p == c for t, p in pairs)
        fp = sum(t != c and p == c for t, p in pairs)
        fn = sum(t == c and p != c for t, p in pairs)
        prec = tp / (tp + fp) if tp + fp else None
        rec = tp / (tp + fn) if tp + fn else None
        f1 = 2 * prec * rec / (prec + rec) if prec and rec else (0.0 if (tp + fp) and (tp + fn) else None)
        per_class[c] = {"precision": prec, "recall": rec, "f1": f1, "support": tp + fn}
    f1s = [v["f1"] for v in per_class.values() if v["f1"] is not None]
    lat = [float(r["latency_s"]) for r in results if r.get("latency_s") is not None]
    tokens = [int(r["tokens"]) for r in results if r.get("tokens") is not None]
    return {
        "n": n,
        "failed": len(failed),
        "accuracy": round(correct / n, 3) if n else None,
        "macro_f1": round(mean(f1s), 3) if f1s else None,
        "false_go": len(false_go),
        "false_go_ids": false_go,
        "missed_go": len(missed_go),
        "abstained": len(abstained),
        "confusion": confusion(pairs),
        "per_class": per_class,
        "latency_mean_s": round(mean(lat), 2) if lat else None,
        "latency_p95_s": p95(lat),
        "tokens_mean": round(mean(tokens)) if tokens else None,
        "cost_usd": round(sum(float(r.get("cost_usd") or 0) for r in results), 4),
    }


def compare(current: dict[str, Any], baseline: dict[str, Any], tolerance: float = 0.05) -> list[str]:
    """Regressions against the stored baseline; an empty list means the gate passes."""
    problems = []
    if current.get("accuracy") is not None and baseline.get("accuracy") is not None:
        if current["accuracy"] < baseline["accuracy"] - tolerance:
            problems.append(f"accuracy {current['accuracy']} < baseline {baseline['accuracy']} - {tolerance}")
    if current.get("false_go", 0) > baseline.get("false_go", 0):
        problems.append(f"false GOs {current['false_go']} > baseline {baseline['false_go']}")
    total = current.get("n", 0) + current.get("failed", 0)
    if total and current.get("failed", 0) / total > 0.1:
        problems.append(f"{current['failed']} of {total} runs failed (> 10%)")
    return problems


def markdown(title: str, m: dict[str, Any], problems: list[str] | None = None) -> str:
    short = {"GO": "GO", "PIVOT": "PIVOT", "NO-GO": "NO-GO", "INSUFFICIENT_EVIDENCE": "INSUF"}
    lines = [
        f"# {title}",
        "",
        f"- ideas scored: {m['n']} (failed runs: {m['failed']})",
        f"- accuracy: {m['accuracy']} · macro F1: {m['macro_f1']}",
        f"- **false GOs: {m['false_go']}** {m['false_go_ids'] or ''}",
        f"- missed GOs: {m['missed_go']} · abstained (INSUFFICIENT EVIDENCE): {m['abstained']}",
        f"- latency mean {m['latency_mean_s']} s, p95 {m['latency_p95_s']} s · tokens per run {m['tokens_mean']}"
        f" · cost ${m['cost_usd']}",
        "",
        "Confusion matrix (rows = label, columns = verdict):",
        "",
        "| label \\ verdict | " + " | ".join(short[c] for c in LABELS) + " |",
        "|---|" + "---|" * len(LABELS),
    ]
    for t in LABELS:
        lines.append(f"| {short[t]} | " + " | ".join(str(m["confusion"][t][p]) for p in LABELS) + " |")
    if problems is not None:
        lines += ["", "Gate: " + ("PASS" if not problems else "FAIL"), *[f"- {p}" for p in problems]]
    return "\n".join(lines) + "\n"
