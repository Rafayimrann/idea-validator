"""Eval harness (M13). Runs every labelled idea through the live system, the same way a student
would (register, save the profile, validate, answer questions, approve), and scores the verdicts.

    python -m agenticops.harness --gateway http://gateway:8000 [--set eval/labelled/ideas.yaml]
        [--out eval/results] [--baseline eval/results/baseline.json] [--save-baseline] [--limit N]

Writes <out>/eval-<timestamp>.json (every idea's verdict, scores, the exact VerdictRequest from the
trace, latency and tokens) and .md (confusion matrix, false GOs). With --baseline, exits 1 when the
run regresses (accuracy down by more than 5 points, more false GOs, or >10% failed runs): Jenkins'
nightly job and the k8s eval Job use that exit code.

Each idea gets a fresh account so the duplicate gate never compares labelled ideas with each other."""

import argparse
import asyncio
import json
import logging
import os
import secrets
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from agenticops import labelled
from agenticops.metrics import compare, markdown, score

log = logging.getLogger("harness")
TERMINAL = {"SUCCEEDED", "FAILED"}


class Gateway:
    def __init__(self, base: str, client: httpx.AsyncClient) -> None:
        self.base = base.rstrip("/") + "/api"
        self.c = client
        self.token = ""
        self.creds: dict[str, str] = {}

    async def call(self, method: str, path: str, body: Any = None) -> Any:
        relogged = False
        for attempt in range(6):
            r = await self.c.request(
                method,
                self.base + path,
                json=body,
                headers={"authorization": f"Bearer {self.token}"} if self.token else {},
            )
            if r.status_code == 429:  # the gateway's run limiter: wait as told
                wait = float(r.headers.get("retry-after", "10"))
                log.info("rate limited; waiting %.0f s", wait)
                await asyncio.sleep(min(wait, 60))
                continue
            if r.status_code == 401 and self.creds and not relogged and not path.startswith("/auth/"):
                # a full eval outlives the access token: log in again and repeat the call once
                relogged = True
                self.token = (await self.call("POST", "/auth/login", self.creds))["access_token"]
                continue
            if r.status_code >= 500 and attempt < 2:
                await asyncio.sleep(2 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
            return r.json()
        raise RuntimeError(f"{method} {path}: still rate limited")

    async def account(self) -> None:
        self.creds = {"email": f"eval-{secrets.token_hex(6)}@example.com", "password": secrets.token_urlsafe(16)}
        self.token = (await self.call("POST", "/auth/register", self.creds))["access_token"]


def _answer_for(q: dict[str, Any], given: dict[str, str]) -> str:
    if q["question_id"] in given:
        return given[q["question_id"]]
    fits = [o for o in q["options"] if o.get("feasibility_pass")]
    return str((fits or q["options"])[0]["value"])


async def run_one(gw: Gateway, idea: labelled.LabelledIdea, approve: bool, timeout_s: float) -> dict[str, Any]:
    out: dict[str, Any] = {"id": idea.id, "label": idea.label, "title": idea.title}
    start = time.monotonic()
    try:
        await gw.account()
        await gw.call("PUT", "/profile", idea.profile)
        run_id = (await gw.call("POST", "/validate", {"title": idea.title, "text": idea.text}))["run_id"]
        out["run_id"] = run_id
        run: dict[str, Any] = {}
        while time.monotonic() - start < timeout_s:
            run = await gw.call("GET", f"/runs/{run_id}")
            status = run["status"]
            if status in TERMINAL:
                break
            pending = run.get("pending") or {}
            if status == "WAITING_FOR_ANSWER":
                answers = [
                    {"question_id": q["question_id"], "value": _answer_for(q, idea.answers)}
                    for q in pending.get("questions", [])
                ]
                out.setdefault("answers", []).extend(answers)
                await gw.call("POST", f"/runs/{run_id}/answer", {"answers": answers})
            elif status == "WAITING_FOR_APPROVAL":
                out.setdefault("approvals", []).append(pending.get("approval", {}).get("step"))
                await gw.call("POST", f"/runs/{run_id}/approve", {"approve": approve})
            await asyncio.sleep(1.0)
        out["latency_s"] = round(time.monotonic() - start, 2)
        out["status"] = run.get("status")
        out["tokens"] = (run.get("budget") or {}).get("tokens_used")
        out["cost_usd"] = run.get("cost_usd", 0.0)
        v = run.get("verdict")
        if run.get("status") != "SUCCEEDED" or not v:
            out["error"] = run.get("error") or f"run ended {run.get('status')}"
            return out
        out.update(
            verdict=v["verdict"],
            score=v["score"],
            confidence=v["confidence"],
            stability=v["stability"],
            scores={s["dimension"]: s["score"] for s in v["scores"]},
            models=sorted({s["model"] for s in v["scores"]}),
            gates={k: g["status"] for k, g in v["gates"].items()},
            versions=v["versions"],
        )
        try:  # the exact M11 input, so verdict tuning can re-decide offline
            trace = await gw.call("GET", f"/runs/{run_id}/trace")
            req = [t["input"] for t in trace if t.get("tool") == "verdict" and t.get("input")]
            if req:
                out["verdict_request"] = req[0]
        except RuntimeError as e:
            log.warning("no trace for %s: %s", run_id, e)
    except Exception as e:  # one bad idea must not stop the evaluation
        out["error"] = f"{type(e).__name__}: {e}"
        out["latency_s"] = round(time.monotonic() - start, 2)
    return out


async def run_all(
    gateway: str,
    ideas: list[labelled.LabelledIdea],
    concurrency: int = 2,
    approve: bool = True,
    timeout_s: float = 300.0,
) -> list[dict[str, Any]]:
    sem = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(timeout=60.0) as client:

        async def one(i: labelled.LabelledIdea) -> dict[str, Any]:
            async with sem:
                r = await run_one(Gateway(gateway, client), i, approve, timeout_s)
                log.info("%s: label %s -> %s %s", i.id, i.label, r.get("verdict"), r.get("error") or "")
                return r

        return list(await asyncio.gather(*(one(i) for i in ideas)))


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    p = argparse.ArgumentParser(prog="python -m agenticops.harness")
    p.add_argument("--gateway", default=os.environ.get("GATEWAY_URL", "http://gateway:8000"))
    p.add_argument("--set", default=os.environ.get("LABELLED_SET") or str(labelled.DEFAULT))
    p.add_argument("--out", default=os.environ.get("EVAL_OUT", "eval/results"))
    p.add_argument("--baseline", default=os.environ.get("EVAL_BASELINE"))
    p.add_argument("--save-baseline", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--concurrency", type=int, default=2)
    p.add_argument("--decline", action="store_true", help="decline approvals instead of approving")
    p.add_argument("--allow-unlabelled", action="store_true", help="run ideas without a resolved label too")
    p.add_argument(
        "--allow-heuristic", action="store_true", help="save a baseline even if some ideas fell back to the heuristic"
    )
    a = p.parse_args(argv)

    ideas = labelled.load(a.set)
    todo = [i for i in ideas if i.label or a.allow_unlabelled]
    if not todo:
        print(
            f"no labelled ideas in {a.set}: fill in 'label' first "
            "(see the header of that file and docs/PHASE2_3_MANUAL_STEPS.md)",
            file=sys.stderr,
        )
        return 2
    if a.limit:
        todo = todo[: a.limit]
    results = asyncio.run(run_all(a.gateway, todo, a.concurrency, approve=not a.decline))
    m = score(results)
    m["agreement"] = labelled.agreement(ideas)
    # ideas scored (partly) by the offline heuristic: the hosted model was down or out of quota
    m["heuristic_scored"] = sorted(
        str(r["id"]) for r in results if any(str(x).startswith("heuristic") for x in (r.get("models") or []))
    )
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    problems: list[str] | None = None
    if a.baseline and Path(a.baseline).exists():
        problems = compare(m, json.loads(Path(a.baseline).read_text(encoding="utf-8"))["metrics"])
    doc = {"created_at": stamp, "set": a.set, "metrics": m, "problems": problems, "results": results}
    (out / f"eval-{stamp}.json").write_text(json.dumps(doc, indent=2, default=str))
    ag = m["agreement"]
    report = markdown(f"Eval {stamp}", m, problems) + (
        f"\nLabeller agreement: {ag['agreement']} raw, Cohen's kappa {ag['kappa']} over {ag['n']} ideas.\n"
        if ag["n"]
        else ""
    )
    if m["heuristic_scored"]:
        report += (
            f"\n**Warning:** {len(m['heuristic_scored'])} ideas were scored (partly) by the offline heuristic, "
            f"not the hosted model: {', '.join(m['heuristic_scored'])}. Check the Groq key and daily quota, "
            "then run again (degraded verdicts are not cached, so only these ideas cost tokens again).\n"
        )
    (out / f"eval-{stamp}.md").write_text(report, encoding="utf-8")
    if a.save_baseline and m["heuristic_scored"] and not a.allow_heuristic:
        print(report)
        print("not saving the baseline: some ideas were scored by the heuristic (use --allow-heuristic to force)")
        return 1
    if a.save_baseline:
        (out / "baseline.json").write_text(json.dumps(doc, indent=2, default=str))
    print(report)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
