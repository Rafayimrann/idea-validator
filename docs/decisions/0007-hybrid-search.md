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
*(Fill in the table from your labelled run: Phase 1 step 11.)*

**Cost.**
- Two queries plus a rerank per search.
- The reranker model (about 80 MB) is baked into the kb image.

**AI use.** Drafted with AI; decision ours.
