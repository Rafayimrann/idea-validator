# 0008: k-means, not HDBSCAN, for niches

**Status:** Accepted (Phase 2). `analyst_svc/clustering.py`, `CLUSTER_METHOD`.

**Context.** M7 groups cards into niches, then tracks each niche's share of launches over time
(rising / flat / saturated). The plan said HDBSCAN.

**Measured on our 1,891 cards** (bge-small embeddings, normalised; HDBSCAN after PCA to 30 dimensions):

| method | clusters | noise (no niche) | biggest | silhouette |
|---|---|---|---|---|
| HDBSCAN leaf, min size 10 | 14 | 1,584 (84 %) | 63 | - |
| HDBSCAN leaf, min size 15 | 8 | 1,444 (76 %) | 189 | - |
| HDBSCAN leaf, min size 25 | 5 | 1,505 (80 %) | 189 | - |
| k-means k = 20 | 20 | 0 | 155 | 0.012 |
| k-means k = 30 | 30 | 0 | 154 | 0.021 |
| k-means k = 40 | 40 (some < 8) | 0 | 132 | 0.026 |

(HDBSCAN with "eom" selection merged nearly everything into one cluster.)

**Decision.**
- Use k-means with k = sqrt(n / 2), capped at 40, fixed `random_state`.
- Dissolve clusters smaller than 8 cards (those cards get "no niche").
- Keep HDBSCAN available with `CLUSTER_METHOD=hdbscan`.

**Why.**
- Short product blurbs don't form dense regions, so HDBSCAN calls most of them noise, and a niche
  map that leaves 80 % of products unassigned is useless for trends.
- k-means assigns every card and is deterministic.
- Silhouette is low for every method: the clusters are topical groupings, not sharply separated
  groups. We say so in the report.

**Cost.**
- k must be chosen; it scales with the data.
- Some niches are broad. The gap analyst and the niche names (from the model, or TF-IDF keywords
  without one) make them usable.

**AI use.** Experiments run with AI help; numbers from our data; decision ours.
