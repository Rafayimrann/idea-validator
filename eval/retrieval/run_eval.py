"""Measure retrieval quality: recall@k and MRR over the hand-labelled queries in queries.yaml.

    python eval/retrieval/run_eval.py --kb-url http://localhost:8004            # measure, write eval/results/
    python eval/retrieval/run_eval.py --kb-url http://localhost:8004 --suggest  # candidates to help YOU label

recall@k: share of a query's relevant cards found in the top k, averaged over queries.
MRR:      1 / rank of the first relevant card (0 if none in the top results), averaged.
Results are compared per card (several chunks of one card count once).
"""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import yaml

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"


def search(client: httpx.Client, kb: str, text: str, k: int) -> list[dict[str, object]]:
    r = client.post(f"{kb}/search", json={"query": text, "k": k})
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


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--kb-url", default="http://localhost:8004")
    p.add_argument("--queries", type=Path, default=HERE / "queries.yaml")
    p.add_argument("--suggest", action="store_true", help="print top-10 candidates per query for labelling")
    p.add_argument("--label", default="vector-only", help="name of the retrieval method being measured")
    p.add_argument("--min-recall", type=float, default=None, help="CI gate: fail if recall@k is below this")
    a = p.parse_args()
    spec = yaml.safe_load(a.queries.read_text())
    k = int(spec.get("k", 5))
    kb = a.kb_url.rstrip("/")
    with httpx.Client(timeout=60) as client:
        if a.suggest:
            for q in spec["queries"]:
                print(f"\n## {q['id']}: {q['text']}")
                seen: set[str] = set()
                for it in search(client, kb, q["text"], 15):
                    if it["card_id"] in seen:
                        continue
                    seen.add(str(it["card_id"]))
                    print(f"- [ ] {it['card_id']}  {it['score']}  {it['card_name']}  ({it['source']})  {it['url']}")
            return 0
        unlabelled = [q["id"] for q in spec["queries"] if not q.get("relevant")]
        if unlabelled:
            print(f"these queries have no relevant ids yet: {unlabelled}. Label them first (--suggest helps).")
            return 2
        rows = []
        for q in spec["queries"]:
            ranked = ranked_cards(search(client, kb, q["text"], 20))
            rec, rr = score(ranked, set(q["relevant"]), k)
            rows.append({"id": q["id"], f"recall@{k}": round(rec, 3), "rr": round(rr, 3)})
    recall = sum(r[f"recall@{k}"] for r in rows) / len(rows)
    mrr = sum(r["rr"] for r in rows) / len(rows)
    result = {
        "method": a.label,
        "k": k,
        f"recall@{k}": round(recall, 3),
        "mrr": round(mrr, 3),
        "queries": rows,
        "measured_at": datetime.now(UTC).isoformat(),
    }
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"retrieval-{a.label}.json"
    out.write_text(json.dumps(result, indent=2))
    print(f"{a.label}: recall@{k}={recall:.3f}  MRR={mrr:.3f}  ({len(rows)} queries) -> {out}")
    if a.min_recall is not None and recall < a.min_recall:
        print(f"FAIL: recall@{k} {recall:.3f} is below the gate {a.min_recall}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
