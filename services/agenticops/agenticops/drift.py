"""Drift report (M13). Compares the latest window with the one before it, from the database:

  data      cards published per source and per niche tag (is the evidence base changing?)
  verdicts  verdict mix, mean score and confidence, per-dimension means
  models    which scorer produced the scores: a jump in "heuristic@v1" means the hosted model is
            failing and the system has been quietly falling back
  ops       model-call error rate and tokens per run, from the trace records

    python -m agenticops.drift [--days 30] [--end 2026-12-01] [--out eval/results] [--fail-on-drift]

Distribution shifts use the population stability index (PSI): < 0.1 stable, 0.1–0.2 moderate,
> 0.2 shifted. Means are flagged when they move by more than the stated tolerance."""

import argparse
import json
import math
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from ideadb.models import CardRow, DimensionScoreRow, TraceRow, VerdictRow
from ideadb.session import dispose, session_factory
from svc_common.aio import run as aio_run

EPS = 1e-4
MEAN_TOLERANCE = {"score": 5.0, "confidence": 0.05, "dimension": 0.5, "error_rate": 0.05}


def psi(a: Counter[str], b: Counter[str]) -> float | None:
    """PSI of distribution b (current) against a (reference)."""
    na, nb = sum(a.values()), sum(b.values())
    if not na or not nb:
        return None
    total = 0.0
    for k in set(a) | set(b):
        pa = max(a[k] / na, EPS)
        pb = max(b[k] / nb, EPS)
        total += (pb - pa) * math.log(pb / pa)
    return round(total, 4)


def level(p: float | None) -> str:
    if p is None:
        return "no data"
    return "stable" if p < 0.1 else ("moderate" if p < 0.2 else "SHIFTED")


def top(c: Counter[str], n: int = 15) -> Counter[str]:
    keep = dict(c.most_common(n))
    rest = sum(v for k, v in c.items() if k not in keep)
    out = Counter(keep)
    if rest:
        out["(other)"] = rest
    return out


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 3) if xs else None


async def window(start: datetime, end: datetime) -> dict[str, Any]:
    async with session_factory()() as s:
        cards = (
            await s.execute(
                select(CardRow.source, CardRow.niche_tags).where(
                    CardRow.published_at >= start.date(), CardRow.published_at < end.date()
                )
            )
        ).all()
        verdicts = (
            await s.execute(
                select(VerdictRow.id, VerdictRow.verdict, VerdictRow.score, VerdictRow.confidence).where(
                    VerdictRow.created_at >= start, VerdictRow.created_at < end
                )
            )
        ).all()
        ids = [v[0] for v in verdicts]
        dims = (
            (
                await s.execute(
                    select(DimensionScoreRow.dimension, DimensionScoreRow.score, DimensionScoreRow.model).where(
                        DimensionScoreRow.verdict_id.in_(ids)
                    )
                )
            ).all()
            if ids
            else []
        )
        llm = (
            await s.execute(
                select(func.count(), func.count(TraceRow.error)).where(
                    TraceRow.kind == "llm_call", TraceRow.ts >= start, TraceRow.ts < end
                )
            )
        ).one()
        per_run = (
            await s.execute(
                select(TraceRow.run_id, func.sum(TraceRow.tokens_in + TraceRow.tokens_out))
                .where(TraceRow.ts >= start, TraceRow.ts < end, TraceRow.run_id.like("run_%"))
                .group_by(TraceRow.run_id)
            )
        ).all()
    tags: Counter[str] = Counter()
    for _, t in cards:
        tags.update(t or ["(untagged)"])
    by_dim: dict[str, list[float]] = {}
    for d, sc, _ in dims:
        by_dim.setdefault(d, []).append(sc)
    return {
        "start": start.date().isoformat(),
        "end": end.date().isoformat(),
        "cards": len(cards),
        "sources": Counter(c[0] for c in cards),
        "tags": top(tags),
        "verdicts": len(verdicts),
        "verdict_mix": Counter(v[1] for v in verdicts),
        "score_mean": _mean([v[2] for v in verdicts if v[2] is not None]),
        "confidence_mean": _mean([v[3] for v in verdicts if v[3] is not None]),
        "dimension_means": {d: _mean(xs) for d, xs in sorted(by_dim.items())},
        "scorer_models": Counter(m for _, _, m in dims),
        "llm_calls": int(llm[0]),
        "llm_error_rate": round(llm[1] / llm[0], 3) if llm[0] else None,
        "tokens_per_run": _mean([float(t or 0) for _, t in per_run]),
    }


def compare(prev: dict[str, Any], cur: dict[str, Any]) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    for key in ("sources", "tags", "verdict_mix", "scorer_models"):
        p = psi(prev[key], cur[key])
        checks.append({"check": key, "psi": p, "status": level(p)})

    def mean_check(name: str, a: float | None, b: float | None, tol: float) -> None:
        if a is None or b is None:
            checks.append({"check": name, "previous": a, "current": b, "status": "no data"})
            return
        moved = abs(b - a) > tol
        checks.append({"check": name, "previous": a, "current": b, "status": "SHIFTED" if moved else "stable"})

    mean_check("score_mean", prev["score_mean"], cur["score_mean"], MEAN_TOLERANCE["score"])
    mean_check("confidence_mean", prev["confidence_mean"], cur["confidence_mean"], MEAN_TOLERANCE["confidence"])
    for d in sorted(set(prev["dimension_means"]) | set(cur["dimension_means"])):
        mean_check(
            f"dimension:{d}",
            prev["dimension_means"].get(d),
            cur["dimension_means"].get(d),
            MEAN_TOLERANCE["dimension"],
        )
    mean_check("llm_error_rate", prev["llm_error_rate"], cur["llm_error_rate"], MEAN_TOLERANCE["error_rate"])
    share = cur["scorer_models"].get("heuristic@v1", 0) / max(1, sum(cur["scorer_models"].values()))
    if cur["scorer_models"] and share > 0.5:
        checks.append({"check": "heuristic_fallback_share", "current": round(share, 3), "status": "SHIFTED"})
    return {"checks": checks, "drifted": [c["check"] for c in checks if c["status"] == "SHIFTED"]}


def markdown(prev: dict[str, Any], cur: dict[str, Any], result: dict[str, Any]) -> str:
    lines = [
        f"# Drift report: {cur['start']} – {cur['end']} vs {prev['start']} – {prev['end']}",
        "",
        f"- cards published: {prev['cards']} → {cur['cards']}",
        f"- verdicts: {prev['verdicts']} → {cur['verdicts']}",
        f"- model calls: {prev['llm_calls']} → {cur['llm_calls']}; tokens per run "
        f"{prev['tokens_per_run']} → {cur['tokens_per_run']}",
        "",
        "| check | PSI / previous | current | status |",
        "|---|---|---|---|",
    ]
    for c in result["checks"]:
        a = c.get("psi", c.get("previous", ""))
        lines.append(f"| {c['check']} | {a} | {c.get('current', '')} | {c['status']} |")
    lines += ["", "Drifted: " + (", ".join(result["drifted"]) or "nothing")]
    return "\n".join(lines) + "\n"


async def build(end: datetime, days: int) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    try:
        cur = await window(end - timedelta(days=days), end)
        prev = await window(end - timedelta(days=2 * days), end - timedelta(days=days))
    finally:
        await dispose()
    return prev, cur, compare(prev, cur)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m agenticops.drift")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--end", type=date.fromisoformat, default=None, help="end of the current window (default: today)")
    ap.add_argument("--out", default="eval/results")
    ap.add_argument("--fail-on-drift", action="store_true")
    a = ap.parse_args(argv)
    end = datetime.combine(a.end, datetime.min.time(), UTC) if a.end else datetime.now(UTC)
    prev, cur, result = aio_run(build(end, a.days))
    text = markdown(prev, cur, result)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = end.strftime("%Y%m%d")
    (out / f"drift-{stamp}.md").write_text(text, encoding="utf-8")
    (out / f"drift-{stamp}.json").write_text(
        json.dumps({"previous": prev, "current": cur, **result}, indent=2, default=str)
    )
    print(text)
    return 1 if (a.fail_on_drift and result["drifted"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
