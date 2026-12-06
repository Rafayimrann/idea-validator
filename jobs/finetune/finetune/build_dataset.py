"""Build the M10t fine-tuning dataset for the single-dimension scorer.

Each example is one (idea, profile, dimension) in exactly the prompt the validators send to
M10 (validators_svc.scorers.build_single_prompt), and the teacher's JSON reply as the target.

  ideas     products (Show HN launches, GitHub projects) from the knowledge base, each rewritten
            as a student idea. The source card is removed from its own evidence, so the model
            must judge from the OTHER products.
            Ideas that look like the labelled set (eval/labelled/ideas.yaml) are excluded, so
            the evaluation stays unseen.
  profiles  the labelled set's student profiles, varied a little (hours, weeks, team size).
  evidence  M6 hybrid search, as in a real run.
  teacher   groq:      the hosted model through M5 /llm (needs GROQ_API_KEY in the tools service).
                       --teacher-mode batch (default): one call per idea scores all six dimensions
                       with the production scorer prompt (scorer@v3), about 4k tokens per idea
                       instead of ~11k, which matters with a daily token cap on the free tier.
                       The training examples are still single-dimension (scorer_single@v3).
            heuristic: validators' feature-based scorer; for checking the pipeline offline only,
                       never for training a model you report on.
  split     by idea (no idea in two splits): train / val / test. The first HAND_CHECK test
            examples are written to hand_check.csv for the two members to check by hand.

Usage (local stack running, from the repository root):
  python -m finetune.build_dataset --teacher groq --ideas 70 --out jobs/finetune/data
Teacher replies are cached in <out>/teacher_cache.jsonl, so a run stopped by the free tier's
rate limits continues where it stopped.
"""

import argparse
import asyncio
import csv
import hashlib
import json
import random
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, select

from agenticops import labelled
from contracts import (
    Abstention,
    Dimension,
    EvidenceItem,
    IdeaInput,
    Profile,
    SearchRequest,
    SearchResponse,
)
from ideadb.models import CardRow
from ideadb.session import session_factory
from scorer_svc.model import REPLY_SCHEMA, BadReply, parse_reply
from svc_common.aio import run as aio_run
from svc_common.http import ServiceError, post_model
from svc_common.prompts import registry
from svc_common.tools_client import ToolsClient
from validators_svc.features import compute
from validators_svc.rubrics import RubricSet
from validators_svc.scorers import build_prompt, build_single_prompt, heuristic_score, output_schema, resolve_ids
from validators_svc.scorers import parse_reply as parse_scores

HAND_CHECK = 60
WORD = re.compile(r"[a-z0-9]+")


@dataclass
class SourceIdea:
    idea_id: str
    card_id: str
    title: str
    text: str
    profile: dict[str, Any]


@dataclass
class Example:
    id: str
    idea_id: str
    card_id: str
    dimension: str
    system: str
    user: str
    target: dict[str, Any]
    teacher: str
    prompt_id: str
    rubric_ref: str
    evidence_ids: list[str]
    heuristic: dict[str, Any] | None
    split: str = ""
    hand_check: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def chat(self) -> dict[str, Any]:
        """The record the trainer reads: chat messages plus metadata."""
        return {
            "messages": [
                {"role": "system", "content": self.system},
                {"role": "user", "content": self.user},
                {"role": "assistant", "content": json.dumps(self.target, ensure_ascii=False)},
            ],
            "meta": {k: v for k, v in asdict(self).items() if k not in ("system", "user", "target", "extra")},
        }


def words(s: str) -> set[str]:
    return {w for w in WORD.findall(s.lower()) if len(w) > 2}


def too_close(title: str, text: str, excluded: list[set[str]], limit: float = 0.5) -> bool:
    """True if the idea overlaps a labelled idea (Jaccard on words) - keeps the eval set unseen."""
    w = words(f"{title} {text}")
    return any(len(w & e) / max(1, len(w | e)) >= limit for e in excluded)


def vary_profile(base: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    p = dict(base)
    p["hours_per_week"] = max(2, min(40, round(float(p["hours_per_week"]) * rng.choice([0.5, 0.75, 1, 1.25, 1.5]))))
    p["weeks_available"] = max(2, min(30, int(p["weeks_available"]) + rng.choice([-4, -2, 0, 2, 4])))
    p["team_size"] = max(1, min(4, int(p["team_size"]) + rng.choice([-1, 0, 0, 1])))
    return p


async def load_cards(n: int, rng: random.Random, excluded: list[set[str]], sources: list[str]) -> list[CardRow]:
    """A seeded sample of product cards (not discussions) with enough text to stand as an idea."""
    async with session_factory()() as s:
        rows = list(
            (
                await s.execute(
                    select(CardRow)
                    .where(
                        func.length(CardRow.summary) > 60,
                        CardRow.source.in_(sources),
                        CardRow.stage != "discussion",
                    )
                    .order_by(CardRow.id)
                )
            ).scalars()
        )
    rng.shuffle(rows)
    out: list[CardRow] = []
    seen_names: set[str] = set()
    for c in rows:
        key = " ".join(sorted(words(c.name)))
        if key in seen_names or too_close(c.name, c.summary, excluded):
            continue
        seen_names.add(key)
        out.append(c)
        if len(out) >= n:
            break
    return out


def as_idea(card: CardRow, profile: dict[str, Any], i: int) -> SourceIdea:
    text = card.summary.strip()
    if card.problem and card.problem not in text:
        text += f" Problem: {card.problem.strip()}"
    if card.customer:
        text += f" For: {card.customer.strip()}"
    return SourceIdea(f"ft{i:04d}", card.id, card.name[:200], text[:1500], profile)


async def search(http: httpx.AsyncClient, kb: str, idea: SourceIdea, k: int) -> list[EvidenceItem]:
    req = SearchRequest(query=f"{idea.title}. {idea.text}"[:2000], k=k + 4, mode="hybrid_rerank")
    for attempt in range(3):
        try:
            r = await post_model(http, f"{kb}/search", req, SearchResponse, "kb")
            break
        except httpx.TransportError:
            # After a long rate-limit wait the pooled connection may have been closed by kb (keep-alive
            # timeout); httpx then fails on the dead connection. A fresh attempt opens a new one.
            if attempt == 2:
                raise
            await asyncio.sleep(2)
    return [e for e in r.items if e.card_id != idea.card_id][:k]


class Teacher:
    def __init__(self, kind: str, tools: ToolsClient | None, cache_path: Path, model: str | None) -> None:
        self.kind = kind
        self.tools = tools
        self.model = model
        self.cache_path = cache_path
        self.cache: dict[str, dict[str, Any]] = {}
        if cache_path.exists():
            for line in cache_path.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                self.cache[row["key"]] = row
        self.calls = 0
        self.failures = 0

    @staticmethod
    def key(system: str, user: str, model: str) -> str:
        return hashlib.sha256(f"{model}\n{system}\n{user}".encode()).hexdigest()[:24]

    async def label(self, system: str, user: str, allowed: list[str]) -> tuple[dict[str, Any], str] | None:
        assert self.tools is not None
        k = self.key(system, user, self.model or "default")
        if k in self.cache:
            return self.cache[k]["target"], self.cache[k]["model"]
        waited = 0
        attempts = 0
        while attempts < 2:
            attempts += 1
            self.calls += 1
            try:
                r = await self.tools.llm(
                    system, user, json_schema=REPLY_SCHEMA, max_tokens=400, model=self.model, temperature=0.0
                )
                rep = parse_reply(r.text, allowed)
            except BadReply:
                continue
            except ServiceError as e:
                if await per_minute_wait(e, waited):
                    waited += 1
                    attempts -= 1
                    continue
                if e.status in (402, 429, 503):  # budget, rate limit (daily cap), no key: stop; rerun resumes
                    raise
                self.failures += 1
                continue
            except httpx.TransportError:  # a pooled connection closed during a wait: retry on a new one
                continue
            target = {
                "score": rep.score,
                "confidence": round(rep.confidence, 2),
                "evidence_ids": rep.evidence_ids,
                "reason": rep.reason,
            }
            row = {"key": k, "target": target, "model": r.model}
            self.cache[k] = row
            with self.cache_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            return target, r.model
        self.failures += 1
        return None

    async def label_all(
        self, system: str, user: str, allowed: list[str]
    ) -> tuple[dict[str, dict[str, Any]], str] | None:
        """Batch mode: ONE call scores all six dimensions with the production prompt (scorer@v3),
        about a third of the tokens of six single calls. Returns targets by dimension."""
        assert self.tools is not None
        k = self.key(system, user, self.model or "default")
        if k in self.cache:
            return self.cache[k]["targets"], self.cache[k]["model"]
        dims = list(Dimension)
        ok = set(allowed)
        waited = 0
        attempts = 0
        while attempts < 2:
            attempts += 1
            self.calls += 1
            try:
                r = await self.tools.llm(
                    system, user, json_schema=output_schema(dims), max_tokens=1500, model=self.model, temperature=0.0
                )
                drafts = parse_scores(r.text, dims)
            except ValueError:
                continue
            except ServiceError as e:
                if await per_minute_wait(e, waited):
                    waited += 1
                    attempts -= 1
                    continue
                if e.status in (402, 429, 503):
                    raise
                self.failures += 1
                continue
            except httpx.TransportError:
                continue
            targets = {
                d.value: {
                    "score": round(min(5.0, max(0.0, dr.score)) * 2) / 2,
                    "confidence": round(min(1.0, max(0.0, dr.confidence)), 2),
                    "evidence_ids": resolve_ids(dr.evidence_ids, ok),
                    "reason": dr.reason.strip()[:600],
                }
                for d, dr in drafts.items()
            }
            row = {"key": k, "targets": targets, "model": r.model}
            self.cache[k] = row
            with self.cache_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            return targets, r.model
        self.failures += 1
        return None


PER_MINUTE_WAITS = 10  # each waits a minute; past that, treat it as an outage and stop


async def per_minute_wait(e: ServiceError, waited: int) -> bool:
    """Groq's free tier has a per-minute limit as well as a daily one, and the tools service gives up
    after a few short retries. A per-minute limit clears within a minute, so wait and try again
    instead of stopping the whole run as if the day's quota were spent."""
    msg = str(e).lower()
    if e.status not in (429, 503) or "per minute" not in msg or waited >= PER_MINUTE_WAITS:
        return False
    print("  per-minute rate limit reached; waiting 60 s", file=sys.stderr)
    await asyncio.sleep(60)
    return True


# Scored from computed features (hours, skills, risk flags); their evidence is the most similar products.
FEATURE_DIMS = frozenset({Dimension.FEASIBILITY, Dimension.RISK, Dimension.LEARNING})


def heuristic_target(h: Any) -> dict[str, Any] | None:
    if isinstance(h, Abstention):
        return None
    return {
        "score": h.score,
        "confidence": round(h.confidence, 2),
        "evidence_ids": list(h.evidence_ids),
        "reason": h.reason,
    }


def split_by_idea(examples: list[Example], rng: random.Random, val_frac: float, hand_check: int) -> None:
    """Whole ideas go to test until it holds `hand_check` examples, then val_frac of ideas to val."""
    by_idea: dict[str, list[Example]] = {}
    for e in examples:
        by_idea.setdefault(e.idea_id, []).append(e)
    ids = sorted(by_idea)
    rng.shuffle(ids)
    n_test = 0
    test_ids: list[str] = []
    while ids and n_test < hand_check:
        i = ids.pop()
        test_ids.append(i)
        n_test += len(by_idea[i])
    n_val = max(1, round(len(ids) * val_frac)) if len(ids) > 2 else 0
    val_ids, train_ids = ids[:n_val], ids[n_val:]
    marked = 0
    for split, group in (("test", test_ids), ("val", val_ids), ("train", train_ids)):
        for i in group:
            for e in by_idea[i]:
                e.split = split
                if split == "test" and marked < hand_check:
                    e.hand_check = True
                    marked += 1


def write_outputs(out: Path, examples: list[Example], manifest: dict[str, Any], ideas: dict[str, SourceIdea]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for split in ("train", "val", "test"):
        with (out / f"{split}.jsonl").open("w", encoding="utf-8") as f:
            for e in examples:
                if e.split == split:
                    f.write(json.dumps(e.chat(), ensure_ascii=False) + "\n")
    with (out / "hand_check.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "example_id",
                "dimension",
                "idea_title",
                "teacher_score",
                "teacher_reason",
                "evidence_ids",
                "checked_by",
                "ok_y_n",
                "corrected_score",
                "note",
            ]
        )
        for e in examples:
            if e.hand_check:
                w.writerow(
                    [
                        e.id,
                        e.dimension,
                        ideas[e.idea_id].title,
                        e.target["score"],
                        e.target["reason"],
                        " ".join(e.target["evidence_ids"]),
                        "",
                        "",
                        "",
                        "",
                    ]
                )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


async def build(args: argparse.Namespace) -> dict[str, Any]:
    rng = random.Random(args.seed)  # noqa: S311 - reproducible sampling, not security
    out = Path(args.out)
    lab = labelled.load(args.labelled)
    excluded = [words(f"{x.title} {x.text}") for x in lab]
    profiles = [x.profile for x in lab]
    rubrics = RubricSet.load(args.rubrics)
    reg = registry()
    cards = await load_cards(args.ideas, rng, excluded, args.sources.split(","))
    if len(cards) < args.ideas:
        print(f"only {len(cards)} usable cards (asked for {args.ideas})", file=sys.stderr)

    tools = ToolsClient(args.tools, caller="finetune") if args.teacher == "groq" else None
    teacher = Teacher(args.teacher, tools, out / "teacher_cache.jsonl", args.model)
    http = httpx.AsyncClient(timeout=60.0)
    examples: list[Example] = []
    ideas: dict[str, SourceIdea] = {}
    skipped = {"abstained": 0, "teacher_failed": 0, "no_evidence": 0, "uncited_feature_score": 0}
    try:
        for i, card in enumerate(cards):
            src = as_idea(card, vary_profile(rng.choice(profiles), rng), i)
            ideas[src.idea_id] = src
            idea = IdeaInput(idea_id=src.idea_id, version=1, title=src.title, text=src.text)
            profile = Profile(user_id="ft", version=1, **src.profile)
            evidence = await search(http, args.kb, src, args.k)
            if not evidence:
                skipped["no_evidence"] += 1
                continue
            f = compute(idea, profile, evidence)
            allowed = sorted(e.evidence_id for e in evidence)
            batch: dict[str, dict[str, Any]] | None = None
            batch_model = ""
            if args.teacher == "groq" and args.teacher_mode == "batch":
                t_sys, t_user, _ = build_prompt("teacher", list(Dimension), rubrics, idea, profile, evidence, f, reg)
                got_all = await teacher.label_all(t_sys, t_user, allowed)
                if got_all is None:
                    skipped["teacher_failed"] += 6
                    continue
                batch, batch_model = got_all
            for dim in Dimension:
                rubric = rubrics.rubrics[dim]
                system, user, prompt_id = build_single_prompt(rubric, idea, profile, evidence, f.as_dict(), reg)
                h = heuristic_target(heuristic_score(dim, f, evidence, profile, rubric.ref))
                if args.teacher == "heuristic":
                    if h is None:
                        skipped["abstained"] += 1
                        continue
                    target, model = h, "heuristic@v1"
                elif batch is not None:
                    target, model = batch[dim.value], batch_model
                    if dim in FEATURE_DIMS and not target["evidence_ids"]:
                        # The prompt asks for the most similar products here. A target that cites nothing
                        # would teach the small model to cite nothing, and M9 abstains on such a score.
                        skipped["uncited_feature_score"] += 1
                        continue
                else:
                    got = await teacher.label(system, user, allowed)
                    if got is None:
                        skipped["teacher_failed"] += 1
                        continue
                    target, model = got
                examples.append(
                    Example(
                        id=f"{src.idea_id}:{dim.value}",
                        idea_id=src.idea_id,
                        card_id=src.card_id,
                        dimension=dim.value,
                        system=system,
                        user=user,
                        target=target,
                        teacher=model,
                        prompt_id=prompt_id,
                        rubric_ref=rubric.ref,
                        evidence_ids=allowed,
                        heuristic=h,
                    )
                )
            print(f"[{i + 1}/{len(cards)}] {src.title[:60]}  examples={len(examples)}", file=sys.stderr)
    finally:
        await http.aclose()
        if tools is not None:
            await tools.aclose()

    split_by_idea(examples, rng, args.val_frac, args.hand_check)
    counts = {s: sum(e.split == s for e in examples) for s in ("train", "val", "test")}
    manifest = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "seed": args.seed,
        "sources": args.sources,
        "teacher": args.teacher,
        "teacher_mode": args.teacher_mode if args.teacher == "groq" else None,
        "teacher_models": sorted({e.teacher for e in examples}),
        "prompt": sorted({e.prompt_id for e in examples}),
        "rubrics": rubrics.set_version,
        "ideas": len(ideas),
        "examples": len(examples),
        "splits": counts,
        "hand_check": sum(e.hand_check for e in examples),
        "per_dimension": {d.value: sum(e.dimension == d.value for e in examples) for d in Dimension},
        "score_histogram": {str(s / 2): sum(e.target["score"] == s / 2 for e in examples) for s in range(11)},
        "excluded_labelled_ids": [x.id for x in lab],
        "skipped": skipped,
        "teacher_calls": teacher.calls,
        "for_training": args.teacher != "heuristic",
    }
    write_outputs(out, examples, manifest, ideas)
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--teacher", choices=["groq", "heuristic"], default="groq")
    ap.add_argument(
        "--teacher-mode",
        choices=["batch", "single"],
        default="batch",
        help="batch: one call per idea for all six dimensions (production prompt, ~1/3 of the tokens); "
        "single: one call per dimension in the training prompt",
    )
    ap.add_argument("--model", default=None, help="teacher model override (default: the tools service's LLM_MODEL)")
    ap.add_argument("--ideas", type=int, default=70, help="ideas to sample (x6 dimensions = examples)")
    ap.add_argument("--sources", default="hackernews,github", help="card sources to draw ideas from")
    ap.add_argument("--k", type=int, default=10, help="evidence items per idea")
    ap.add_argument("--val-frac", type=float, default=0.12)
    ap.add_argument("--hand-check", type=int, default=HAND_CHECK)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--kb", default="http://localhost:8004")
    ap.add_argument("--tools", default="http://localhost:8005")
    ap.add_argument("--labelled", default=None)
    ap.add_argument("--rubrics", default=None)
    ap.add_argument("--out", default="jobs/finetune/data")
    args = ap.parse_args(argv)
    Path(args.out).mkdir(parents=True, exist_ok=True)
    try:
        manifest = aio_run(build(args))
    except ServiceError as e:
        done = (
            sum(1 for _ in (Path(args.out) / "teacher_cache.jsonl").open(encoding="utf-8"))
            if (Path(args.out) / "teacher_cache.jsonl").exists()
            else 0
        )
        print(
            f"stopped: the hosted model is not answering ({e}).\n"
            f"{done} teacher replies are saved in {args.out}/teacher_cache.jsonl. If this is the free tier's "
            "daily limit, run the same command again tomorrow: it continues from there.",
            file=sys.stderr,
        )
        return 3
    print(json.dumps({k: manifest[k] for k in ("examples", "splits", "hand_check", "skipped", "teacher_models")}))
    if manifest["examples"] < 300:
        print(f"warning: {manifest['examples']} examples; the brief asks for 300+ (raise --ideas)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
