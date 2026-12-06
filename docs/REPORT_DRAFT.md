# Idea Generator with Go / No-Go: project report (draft)

> **How to use this draft.** The structure, the design text and every number I could measure are
> filled in. `[[...]]` marks something only you can supply: a number from your runs, a screenshot,
> or your own judgement. The manual step that produces it is named in brackets. Keep it to 10
> pages: the tables and figures carry most of it. Cut text before you cut evidence.

**Course:** CS4032 Software Construction and Development · **Team:** [[names, roll numbers]] ·
**Repository:** [[URL]] · **Commit:** [[final SHA]]

## 1. Problem and approach (½ page)

Students choose projects on gut feeling, and often pick ideas that already exist, that they cannot
build in the time they have, or that nobody needs. Our system gives an evidence-backed verdict:
**GO, PIVOT, NO-GO or INSUFFICIENT EVIDENCE**, with how stable that verdict is and what would make
it GO.

Two principles shape the design:

1. **Models produce evidence, rules produce verdicts.**
   - Language models only score dimensions, and every score must cite evidence that was actually
     retrieved; otherwise the scorer abstains.
   - A deterministic engine (M11) turns the scores into the verdict, using rules in a ConfigMap.
   - So every verdict can be explained, tested and replayed.
2. **The system must stay honest when parts fail.**
   - Every model has a fallback, and the fallback is visible: the model name on each score, a
     "not cached" flag, a drift alert.
   - A missing piece of evidence means INSUFFICIENT EVIDENCE, never an invented score.

## 2. Architecture (1 page)

[[Figure: the diagram from README.md, redrawn.]]

| Module | Responsibility | Key technology |
|---|---|---|
| M1 gateway + UI | auth, rate limits, the API, live progress | FastAPI, JWT/argon2, React 19, SSE |
| M2 storage | data, vectors, caches | Postgres 16 + pgvector, Redis |
| M3 orchestrator | Validate and Discover state machines | resumable steps, budgets, approvals |
| M4 scouts / M6i ingestion | collect and index products | HN, GitHub, Dev.to (+ Product Hunt) |
| M5 tools | the only door to the internet and to the model | allow-list, robots.txt, rate limits |
| M6 knowledge base | hybrid search | vector + full-text, RRF, cross-encoder |
| M7 analyst | niches, trends, gaps | k-means, TF-IDF, share-of-launch slope |
| M8 ideation | propose and attack ideas | ideator, gap analyst, skeptic |
| M9 validators | four scorers, six dimensions | rubrics + prompts (versioned), features |
| M10 scorer | fine-tuned small model | QLoRA Qwen2.5-1.5B, llama.cpp |
| M11 verdict | the decision | gates, weights, penalties, sensitivity |
| M12 critic | keep only supported objections; input rail | evidence overlap + model judgement |
| M13 AgenticOps | traces, replay, eval, tuning, drift, dashboards | Prometheus, Grafana |
| M14 platform | CI/CD, cluster | GitHub Actions, Jenkins, k3d, kustomize |

**Data:** 1,882 cards from 4 feeds on 3 platforms (about 3,500 chunks), grouped into 31 niches.

## 3. Key design decisions (1½ pages)

Summarise 4–5 of the 14 DDRs in `docs/decisions/`, one paragraph each: what we chose, why, and
what it cost. Recommended:

- **0003 / 0010, the verdict engine.** Gates, then the weighted score, then critic penalties, then
  thresholds, then a sensitivity check over 14 perturbations. Why penalties live in M11 and not in
  the scorers.
- **0007, hybrid search.** [[the four-mode table from manual step 4]].
- **0008, k-means instead of HDBSCAN.** HDBSCAN left 76–84 % of cards unassigned on our data;
  k-means assigns every card. Silhouette is low for every method (0.012–0.026), and we say so.
- **0012, trace service and replay.** Replay turns "the verdict changed" into a diff.
- **0013, fine-tuned scorer.** Prompt v2 puts the rubric last so llama.cpp reuses its prompt
  cache: median latency fell from 32 s to 7 s per dimension on 4 CPU threads (measured with the
  0.5B test model).

## 4. Evaluation (3 pages)

### 4.1 Retrieval [[step 4]]

| mode | recall@5 | recall@10 |
|---|---|---|
| vector | [[ ]] | [[ ]] |
| keyword | [[ ]] | [[ ]] |
| hybrid (RRF) | [[ ]] | [[ ]] |
| hybrid + rerank | [[ ]] | [[ ]] |

### 4.2 End-to-end verdicts on the labelled set [[steps 5–6]]

- 40 ideas, each with a student profile, labelled independently by both members.
  Agreement: [[raw %]], Cohen's kappa [[κ]].
- Disagreements were resolved together. [[One sentence on what you disagreed about most.]]
- [[Confusion matrix before tuning, from eval-<time>.md.]]
- **False GOs** (the costly error: a student starts a doomed project): [[n, with ids, and one
  sentence on why each happened]].
- Accuracy [[ ]], macro F1 [[ ]], mean latency [[ ]] s, tokens per run [[ ]].

### 4.3 Threshold tuning [[step 6]]

We grid-searched T_go, T_no, the floor and the minimum confidence, with 5-fold cross-validation.
False GOs cost twice as much as other errors, and smaller moves were preferred.
[[Table from tuning-<time>.md: current vs suggested values, CV accuracy and false GOs. Then the
confusion matrix after tuning, and what you adopted in config/verdict.yaml (or why you did not).]]

### 4.4 Fine-tuned scorer (M10) [[step 7]]

- **Data:** [[n]] examples from [[n]] ideas, split by idea: [[train/val/test]].
  - The teacher is `openai/gpt-oss-120b` on Groq, scoring all six dimensions per call.
  - The labelled-set ideas are excluded.
  - The 60 test examples were not hand-checked, so the gold score in the comparison is the teacher's score.
- **Training:** QLoRA settings are in `jobs/finetune/config.yaml`.
  [[Figure: loss.png; best validation loss [[ ]] at step [[ ]].]]

| backend | usable replies | MAE | within 0.5 | invented ids | p50 latency |
|---|---|---|---|---|---|
| fine-tuned (1.5B, CPU) | [[ ]] | [[ ]] | [[ ]] | [[ ]] | [[ ]] |
| hosted (gpt-oss-120b) | [[ ]] | [[ ]] | [[ ]] | [[ ]] | [[ ]] |
| heuristic | [[ ]] | [[ ]] | [[ ]] | — | — |

**Where fine-tuning did not help:** [[one case from the "did not help" list: the dimension, gold vs
fine-tuned vs the better backend, and why you think it failed (too few examples of that score
level? evidence it had to read across several cards?)]].

Already observed in the integration test: an untrained 0.5B model cited no evidence for
feasibility. The validators therefore abstained on that dimension, and the verdict became
INSUFFICIENT EVIDENCE instead of a guessed score. That is the guardrail working as designed.

### 4.5 Behaviour under failure

The tests (`services/agenticops/tests/test_behaviour.py`) inject:

- invalid JSON from the model;
- a missing dimension;
- tool timeouts;
- empty sources;
- a poisoned web page with instructions hidden in it.

Each one degrades visibly: a retry, a fallback, an abstention, or the instructions stripped and
counted. A verdict built on fallbacks is never cached, so the next run tries the model again.
[[Optional: one drift report excerpt.]]

## 5. Platform and operations (1½ pages)

- **CI (every PR):**
  - ruff, mypy, shellcheck, schema-drift check;
  - 274 Python tests and 15 UI tests;
  - 15 Docker images, each scanned by Trivy;
  - kubeconform on 70 Kubernetes objects;
  - a retrieval-quality gate.

  [[📸 green PR checks; 📸 the deliberately failing run.]]
- **CD (Jenkins):** test → build → push → deploy → smoke test and NetworkPolicy test. A failure
  rolls back every deployment. A nightly job runs the eval against the baseline.
  [[📸 green pipeline; 📸 failed build with its rollback.]]
- **Cluster:**
  - k3d with an HPA on the gateway (2–5 replicas at 70 % CPU);
  - default-deny NetworkPolicies in both directions (only M5 reaches the internet; each service
    accepts only its callers);
  - CronJobs for ingestion, analyst and drift;
  - requests and limits set from `kubectl top` [[table or 📸]].
- **Observability:** an 18-panel Grafana dashboard and 5 alert rules. [[📸 dashboard after a few
  runs.]] Central traces, and replay with exit codes. [[📸 a replay of a real run.]]

## 6. Limitations and future work (½ page)

- The free Groq tier caps tokens per day, so a full evaluation takes several days. A paid tier or
  a local model would remove that.
- Product blurbs cluster weakly (low silhouette), so niches are broad.
- The heuristic fallback is rough; it exists to stay honest, not to be good.
- The fine-tuned model is trained on 300–400 examples. More hand-checked data would help most on
  [[the dimension where it did worst]].
- The orchestrator is a single replica: it resumes runs after a restart, but it does not share
  work between replicas.

## 7. Team, process and AI use (½ page)

[[Contribution table (docs/contributions.md), matching `git shortlog -sne`.]]
[[Process: issues, PRs, reviews, the deliberate merge conflict.]]
[[AI use, summarised from docs/ai-usage-log.md: what you used it for, what you checked by hand, and
one place where it was wrong and you caught it.]]

## Appendix (does not count toward 10 pages, if allowed)

- The DDR index (0001–0014).
- Screenshots.
- `docs/OPERATIONS.md`.
