# 0007: Hybrid search (vector + keyword, RRF) with a cross-encoder reranker

**Status:** Accepted (Phase 2). `SearchRequest.mode`, default `hybrid_rerank`.

**Context.** Pure vector search (Phase 1) misses exact product and tool names. Pure keyword search
misses paraphrases ("split rent" vs "share bills"). The evidence gate counts independent sources, so
missing relevant cards turns GO ideas into INSUFFICIENT_EVIDENCE.

**Decision.**
1. Run pgvector cosine search and Postgres full-text search, each top 40 (or 4 × k).
2. Merge them with Reciprocal Rank Fusion (k = 60).
3. Rerank the top 30 with a small cross-encoder (`ms-marco-MiniLM-L-6-v2`, ONNX via fastembed, CPU).

`score` on each item stays the cosine similarity, so the evidence gate thresholds keep their meaning
whatever the mode. All four modes stay selectable, so they can be compared.

**Why.**
- RRF needs no score calibration between the two lists.
- The reranker is small enough for CPU and adds about 100 ms per query.

**Evidence.** `eval/retrieval/run_eval.py --compare` measures recall@k for each mode on the
labelled queries. CI rebuilds the index from the frozen snapshot and fails if `hybrid_rerank`
recall@5 drops more than 0.02 below `eval/retrieval/baseline.json`.
Measured on the 20 hand-labelled queries (`eval/retrieval/queries.yaml`):

| mode | recall@5 | recall@10 | MRR |
|---|---|---|---|
| vector | 0.405 | 0.584 | 0.554 |
| keyword | 0.402 | 0.604 | 0.615 |
| hybrid (RRF) | 0.506 | 0.720 | 0.653 |
| hybrid + rerank | 0.540 | 0.834 | 0.629 |

Hybrid search beats either method alone on both recall measures. The reranker lifts recall@10 from 0.720 to 0.834 and recall@5 from 0.506 to 0.540, while MRR is slightly lower (0.653 for hybrid, 0.629 with the reranker): it finds more relevant cards but does not always put the first one on top.

**Cost.**
- Two queries plus a rerank per search.
- The reranker model (about 80 MB) is baked into the kb image.

**AI use.** Drafted with AI; decision ours.
