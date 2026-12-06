"""Compare the fine-tuned scorer with the hosted model and the heuristic on the test split.

Gold score per example: the hand-checked score where a member corrected it in hand_check.csv
(ok_y_n = n and corrected_score set), otherwise the teacher's score. Only test examples are used.

  finetuned  M10 /score (the llama.cpp model). Replies where M10 fell back to the hosted model
             are counted separately and left out of the fine-tuned numbers.
  hosted     the hosted model through M5 /llm, same prompt.
  heuristic  validators' feature scorer (stored in the dataset when it was built).

Writes eval/results/finetune-compare-<time>.md and .json, including the cases where the
fine-tuned model did worse than the heuristic or the hosted model ("where it did not help").

  python -m finetune.compare --data jobs/finetune/data --scorer http://localhost:8013 --tools http://localhost:8005
"""

import argparse
import asyncio
import csv
import json
import statistics
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from contracts import Dimension, ModelScoreRequest, ModelScoreResponse
from scorer_svc.model import REPLY_SCHEMA, BadReply, parse_reply
from svc_common.http import ServiceError, post_model
from svc_common.tools_client import ToolsClient

BACKENDS = ("finetuned", "hosted", "heuristic")


@dataclass
class Reply:
    score: float | None  # None: no usable reply
    latency_ms: int = 0
    dropped_ids: int = 0
    fallback: bool = False
    reason: str = ""
    error: str = ""


@dataclass
class Case:
    id: str
    dimension: str
    system: str
    user: str
    evidence_ids: list[str]
    teacher: float
    gold: float
    gold_from: str
    heuristic: float | None
    replies: dict[str, Reply] = field(default_factory=dict)


def load_cases(data: Path) -> list[Case]:
    corrections: dict[str, float] = {}
    hc = data / "hand_check.csv"
    if hc.exists():
        with hc.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if (row.get("ok_y_n") or "").strip().lower() == "n" and (row.get("corrected_score") or "").strip():
                    corrections[row["example_id"]] = float(row["corrected_score"])
    cases = []
    for line in (data / "test.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        m = r["meta"]
        target = json.loads(r["messages"][2]["content"])
        gold_from = "hand" if m["id"] in corrections else "teacher"
        cases.append(
            Case(
                id=m["id"],
                dimension=m["dimension"],
                system=r["messages"][0]["content"],
                user=r["messages"][1]["content"],
                evidence_ids=m["evidence_ids"],
                teacher=float(target["score"]),
                gold=corrections.get(m["id"], float(target["score"])),
                gold_from=gold_from,
                heuristic=(m.get("heuristic") or {}).get("score"),
            )
        )
    return cases


async def ask_finetuned(http: httpx.AsyncClient, url: str, c: Case) -> Reply:
    req = ModelScoreRequest(
        run_id="",
        dimension=Dimension(c.dimension),
        rubric_ref="",
        system=c.system,
        user=c.user,
        evidence_ids=c.evidence_ids,
    )
    t0 = time.perf_counter()
    try:
        r = await post_model(http, f"{url}/score", req, ModelScoreResponse, "scorer")
    except (ServiceError, httpx.HTTPError) as e:
        return Reply(None, int((time.perf_counter() - t0) * 1000), error=str(e)[:200])
    return Reply(r.score, r.latency_ms, 0, r.fallback_used, r.reason)


async def ask_hosted(tools: ToolsClient, c: Case) -> Reply:
    t0 = time.perf_counter()
    try:
        r = await tools.llm(c.system, c.user, json_schema=REPLY_SCHEMA, max_tokens=400, temperature=0.0)
        rep = parse_reply(r.text, c.evidence_ids)
    except (ServiceError, httpx.HTTPError, BadReply) as e:
        return Reply(None, int((time.perf_counter() - t0) * 1000), error=str(e)[:200])
    return Reply(rep.score, r.latency_ms, len(rep.dropped_ids), False, rep.reason)


def summarize(cases: list[Case], backend: str) -> dict[str, Any]:
    used = [c for c in cases if backend in c.replies and not c.replies[backend].fallback]
    ok = [c for c in used if c.replies[backend].score is not None]
    errs = [abs(float(c.replies[backend].score) - c.gold) for c in ok]  # type: ignore[arg-type]
    per_dim = {}
    for d in Dimension:
        e = [abs(float(c.replies[backend].score) - c.gold) for c in ok if c.dimension == d.value]  # type: ignore[arg-type]
        per_dim[d.value] = round(statistics.fmean(e), 3) if e else None
    lat = [c.replies[backend].latency_ms for c in ok if c.replies[backend].latency_ms]
    return {
        "asked": len(used),
        "fell_back": sum(1 for c in cases if backend in c.replies and c.replies[backend].fallback),
        "usable": len(ok),
        "usable_rate": round(len(ok) / len(used), 3) if used else None,
        "mae": round(statistics.fmean(errs), 3) if errs else None,
        "within_0_5": round(sum(x <= 0.5 for x in errs) / len(errs), 3) if errs else None,
        "within_1_0": round(sum(x <= 1.0 for x in errs) / len(errs), 3) if errs else None,
        "invented_ids": sum(c.replies[backend].dropped_ids for c in ok),
        "latency_ms_p50": int(statistics.median(lat)) if lat else None,
        "mae_by_dimension": per_dim,
    }


def did_not_help(cases: list[Case], n: int = 5) -> list[dict[str, Any]]:
    """Test cases where the fine-tuned score was further from gold than another backend's."""
    rows = []
    for c in cases:
        ft = c.replies.get("finetuned")
        if ft is None or ft.score is None or ft.fallback:
            continue
        ft_err = abs(ft.score - c.gold)
        others = {
            b: abs(float(c.replies[b].score) - c.gold)  # type: ignore[arg-type]
            for b in ("hosted", "heuristic")
            if b in c.replies and c.replies[b].score is not None
        }
        if others and ft_err > min(others.values()):
            best = min(others, key=lambda b: others[b])
            rows.append(
                {
                    "id": c.id,
                    "dimension": c.dimension,
                    "gold": c.gold,
                    "finetuned": ft.score,
                    "better": best,
                    "better_score": c.replies[best].score,
                    "gap": round(ft_err - others[best], 2),
                    "finetuned_reason": ft.reason[:300],
                }
            )
    return sorted(rows, key=lambda r: -float(str(r["gap"])))[:n]


def markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        "# Fine-tuned scorer vs hosted vs heuristic",
        "",
        f"Test examples: {report['n']} (gold from hand check: {report['gold_from_hand']}, from teacher: "
        f"{report['n'] - report['gold_from_hand']}). Dataset: `{report['data']}`.",
        "",
        "| backend | usable | MAE | within 0.5 | within 1.0 | invented ids | p50 latency ms | fell back |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for b in BACKENDS:
        if b in s:
            x = s[b]
            lines.append(
                f"| {b} | {x['usable']}/{x['asked']} | {x['mae']} | {x['within_0_5']} | {x['within_1_0']} | "
                f"{x['invented_ids']} | {x['latency_ms_p50']} | {x['fell_back']} |"
            )
    lines += ["", "MAE by dimension:", "", "| dimension | " + " | ".join(b for b in BACKENDS if b in s) + " |"]
    lines.append("|---|" + "---|" * sum(b in s for b in BACKENDS))
    for d in Dimension:
        lines.append(
            f"| {d.value} | " + " | ".join(str(s[b]["mae_by_dimension"][d.value]) for b in BACKENDS if b in s) + " |"
        )
    lines += ["", "## Where fine-tuning did not help", ""]
    if not report["did_not_help"]:
        lines.append("No test case where another backend was closer to gold.")
    for r in report["did_not_help"]:
        lines.append(
            f"- `{r['id']}` ({r['dimension']}): gold {r['gold']}, fine-tuned {r['finetuned']}, "
            f'{r["better"]} {r["better_score"]} (closer by {r["gap"]}). Fine-tuned reason: "{r["finetuned_reason"]}"'
        )
    return "\n".join(lines) + "\n"


async def run(args: argparse.Namespace) -> dict[str, Any]:
    cases = load_cases(Path(args.data))
    if args.limit:
        cases = cases[: args.limit]
    for c in cases:
        if c.heuristic is not None:
            c.replies["heuristic"] = Reply(float(c.heuristic))
    sem = asyncio.Semaphore(args.concurrency)
    http = httpx.AsyncClient(timeout=120.0)
    tools = ToolsClient(args.tools, caller="finetune-compare") if args.tools else None

    async def one(c: Case) -> None:
        async with sem:
            if args.scorer:
                c.replies["finetuned"] = await ask_finetuned(http, args.scorer.rstrip("/"), c)
            if tools is not None:
                c.replies["hosted"] = await ask_hosted(tools, c)

    try:
        await asyncio.gather(*(one(c) for c in cases))
    finally:
        await http.aclose()
        if tools is not None:
            await tools.aclose()
    backends = [b for b in BACKENDS if any(b in c.replies for c in cases)]
    return {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "data": args.data,
        "n": len(cases),
        "gold_from_hand": sum(c.gold_from == "hand" for c in cases),
        "summary": {b: summarize(cases, b) for b in backends},
        "did_not_help": did_not_help(cases),
        "errors": [
            {"id": c.id, "backend": b, "error": r.error} for c in cases for b, r in c.replies.items() if r.error
        ][:20],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="jobs/finetune/data")
    ap.add_argument("--scorer", default="", help="M10 base URL; empty skips the fine-tuned model")
    ap.add_argument("--tools", default="", help="M5 base URL; empty skips the hosted model")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--concurrency", type=int, default=2)
    ap.add_argument("--out", default="eval/results")
    args = ap.parse_args(argv)
    report = asyncio.run(run(args))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    (out / f"finetune-compare-{stamp}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md = markdown(report)
    (out / f"finetune-compare-{stamp}.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"wrote {out}/finetune-compare-{stamp}.md", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
