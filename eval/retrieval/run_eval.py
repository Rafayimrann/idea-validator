"""Measure retrieval quality: recall@k and MRR over the hand-labelled queries in queries.yaml.

    python eval/retrieval/run_eval.py --kb-url http://localhost:8004 --mode vector      # one method
    python eval/retrieval/run_eval.py --kb-url http://localhost:8004 --compare          # all four methods
    python eval/retrieval/run_eval.py --kb-url http://localhost:8004 --suggest          # pooled candidates to label
    python eval/retrieval/run_eval.py --mode hybrid_rerank --gate eval/retrieval/baseline.json   # CI gate
    python eval/retrieval/run_eval.py --mode hybrid_rerank --save-baseline eval/retrieval/baseline.json

recall@k: share of a query's relevant cards found in the top k, averaged over queries.
MRR:      1 / rank of the first relevant card (0 if none in the top 20), averaged.
Results are compared per card (several chunks of one card count once).

Labelling candidates are POOLED: the union of every method's top results, shuffled and shown without
scores, so the labels do not favour the method that produced them.
"""

import argparse
import json
import random
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import yaml

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
MODES = ["vector", "keyword", "hybrid", "hybrid_rerank"]


def search(client: httpx.Client, kb: str, text: str, k: int, mode: str) -> list[dict[str, object]]:
    r = client.post(f"{kb}/search", json={"query": text, "k": k, "mode": mode})
    r.raise_for_status()
    items: list[dict[str, object]] = r.json()["items"]
    return items


def ranked_cards(items: list[dict[str, object]]) -> list[str]:
    out: list[str] = []
    for it in items:
        cid = str(it["card_id"])
        if cid not in out:
            out.append(cid)
    return out


def score(ranked: list[str], relevant: set[str], k: int) -> tuple[float, float]:
    top = ranked[:k]
    recall = len(relevant & set(top)) / len(relevant)
    rr = next((1 / (i + 1) for i, c in enumerate(ranked) if c in relevant), 0.0)
    return recall, rr


def measure(client: httpx.Client, kb: str, spec: dict[str, object], mode: str) -> dict[str, object]:
    k = int(spec.get("k", 5))  # type: ignore[call-overload]
    rows = []
    for q in spec["queries"]:  # type: ignore[union-attr, attr-defined]
        ranked = ranked_cards(search(client, kb, q["text"], 20, mode))
        rec, rr = score(ranked, set(q["relevant"]), k)
        rec10, _ = score(ranked, set(q["relevant"]), 10)
        rows.append({"id": q["id"], f"recall@{k}": round(rec, 3), "recall@10": round(rec10, 3), "rr": round(rr, 3)})
    recall = sum(float(r[f"recall@{k}"]) for r in rows) / len(rows)  # type: ignore[arg-type]
    mrr = sum(float(r["rr"]) for r in rows) / len(rows)  # type: ignore[arg-type]
    recall10 = sum(float(r["recall@10"]) for r in rows) / len(rows)  # type: ignore[arg-type]
    return {
        "method": mode,
        "k": k,
        f"recall@{k}": round(recall, 3),
        "recall@10": round(recall10, 3),
        "mrr": round(mrr, 3),
        "queries": rows,
        "measured_at": datetime.now(UTC).isoformat(),
    }


def suggest(client: httpx.Client, kb: str, spec: dict[str, object], depth: int) -> None:
    rng = random.Random(42)  # noqa: S311 - fixed shuffle so both labellers see the same order
    print("# Retrieval labelling candidates (pooled from all search methods, shuffled, no scores)")
    print("# Tick the cards that are truly relevant, then copy their ids into queries.yaml.")
    for q in spec["queries"]:  # type: ignore[union-attr, attr-defined]
        pool: dict[str, dict[str, object]] = {}
        for mode in MODES:
            for it in search(client, kb, q["text"], depth, mode):
                pool.setdefault(str(it["card_id"]), it)
        items = list(pool.values())
        rng.shuffle(items)
        print(f"\n## {q['id']}: {q['text']}")
        for it in items:
            print(f"- [ ] {it['card_id']}  {it['card_name']}  ({it['source']})  {it['url']}")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--kb-url", default="http://localhost:8004")
    p.add_argument("--queries", type=Path, default=HERE / "queries.yaml")
    p.add_argument("--mode", choices=MODES, default="hybrid_rerank")
    p.add_argument("--compare", action="store_true", help="measure all four methods")
    p.add_argument("--suggest", action="store_true", help="print pooled candidates for labelling")
    p.add_argument("--depth", type=int, default=8, help="results per method in the labelling pool")
    p.add_argument("--gate", type=Path, help="baseline JSON; fail if recall@k drops more than --tolerance below it")
    p.add_argument("--tolerance", type=float, default=0.02)
    p.add_argument("--save-baseline", type=Path, help="write this run's result as the new baseline JSON")
    a = p.parse_args()
    spec = yaml.safe_load(a.queries.read_text())
    kb = a.kb_url.rstrip("/")
    with httpx.Client(timeout=120) as client:
        if a.suggest:
            suggest(client, kb, spec, a.depth)
            return 0
        unlabelled = [q["id"] for q in spec["queries"] if not q.get("relevant")]
        if unlabelled:
            print(f"these queries have no relevant ids yet: {unlabelled}. Label them first (--suggest helps).")
            return 0 if a.gate else 2  # the CI gate only starts enforcing once labels exist
        RESULTS.mkdir(exist_ok=True)
        k = int(spec.get("k", 5))
        for mode in MODES if a.compare else [a.mode]:
            result = measure(client, kb, spec, mode)
            (RESULTS / f"retrieval-{mode}.json").write_text(json.dumps(result, indent=2))
            print(
                f"{mode:14s} recall@{k}={result[f'recall@{k}']:.3f}  recall@10={result['recall@10']:.3f}  "
                f"MRR={result['mrr']:.3f}"
            )
            if a.save_baseline:
                a.save_baseline.write_text(json.dumps(result, indent=2))
                print(f"baseline saved to {a.save_baseline}")
            if a.gate and not a.gate.exists():
                print(f"no baseline at {a.gate} yet: create it with --save-baseline {a.gate} and commit it")
                return 1
            if a.gate:
                base = json.loads(a.gate.read_text())
                floor = float(base[f"recall@{k}"]) - a.tolerance
                if float(result[f"recall@{k}"]) < floor:  # type: ignore[arg-type]
                    print(f"FAIL: recall@{k} {result[f'recall@{k}']} < baseline {base[f'recall@{k}']} - {a.tolerance}")
                    return 1
                print(f"gate passed (baseline recall@{k}={base[f'recall@{k}']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
