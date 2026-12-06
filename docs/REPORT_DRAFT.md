# Idea Generator with Go / No-Go: project report (draft)

> **How to use this draft.** The structure, the design text and every number I could measure are
> filled in. `[[...]]` marks something only you can supply: a number from your runs, a screenshot,
> or your own judgement. The manual step that produces it is named in brackets. Keep it to 10
> pages: the tables and figures carry most of it. Cut text before you cut evidence.

**Course:** CS4032 Software Construction and Development · **Team:** Rafay and Usman, roll numbers [[roll numbers]] ·
**Repository:** https://github.com/Rafayimrann/idea-validator · **Commit:** [[final SHA at submission]]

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
- **0007, hybrid search.** The four-mode table is in section 4.1.
- **0008, k-means instead of HDBSCAN.** HDBSCAN left 76–84 % of cards unassigned on our data;
  k-means assigns every card. Silhouette is low for every method (0.012–0.026), and we say so.
- **0012, trace service and replay.** Replay turns "the verdict changed" into a diff.
- **0013, fine-tuned scorer.** Prompt v2 puts the rubric last so llama.cpp reuses its prompt
  cache: median latency fell from 32 s to 7 s per dimension on 4 CPU threads (measured with the
  0.5B test model).

## 4. Evaluation (3 pages)

### 4.1 Retrieval

| mode | recall@5 | recall@10 |
|---|---|---|
| vector | 0.405 | 0.584 |
| keyword | 0.402 | 0.604 |
| hybrid (RRF) | 0.506 | 0.720 |
| hybrid + rerank | 0.540 | 0.834 |

### 4.2 End-to-end verdicts on the labelled set [[steps 5–6]]

- 40 ideas, each with a student profile, labelled independently by both members.
  Agreement: 0.55 raw (22 of 40), Cohen's kappa 0.358. These labels were drafted with AI assistance as two reviewers, so this is not yet agreement between the two of us (`docs/ai-usage-log.md`). [[Replace after we relabel independently.]]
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

### 4.4 Fine-tuned scorer (M10)

- **Data:** 301 examples from 52 ideas, split by idea: 208 train / 30 val / 63 test.
  - The teacher is `openai/gpt-oss-120b` on Groq, scoring all six dimensions per call.
  - The labelled-set ideas are excluded.
  - 60 of the 63 test examples were hand-checked against the v2 rubrics: 22 teacher scores were corrected and 38 kept. The comparison uses the corrected score as gold where there is one (`jobs/finetune/data/hand_check.csv`).
- **Training:** QLoRA settings are in `jobs/finetune/config.yaml`.
  Best validation loss 0.671 at step 39; train loss fell from 1.166 to 0.466 (a mild gap on about 200 training examples).

  ![Training and validation loss](screenshots/22a-loss-curve-colab.png)

| backend | usable replies | MAE | within 0.5 | invented ids | p50 latency |
|---|---|---|---|---|---|
| fine-tuned (1.5B, CPU) | 63/63 | 1.175 | 0.302 | 0 | 21.5 s |
| hosted (gpt-oss-120b) | [[ ]] | [[ ]] | [[ ]] | [[ ]] | [[ ]] |
| heuristic | 63/63 | 1.103 | 0.556 | — | — |

Gold is the hand-corrected score for 22 of the 63 test examples and the teacher's score for the other 41. Share within 1.0 point: fine-tuned 0.683, heuristic 0.698. The hosted row needs the Groq quota and is not measured yet.

![Fine-tuning comparison](screenshots/21-finetune-comparison.png)

**The fine-tuned model is not better than the heuristic overall.** It is clearly better on demand (MAE 1.55 against 3.14) and level on learning and differentiation, but worse on feasibility (2.09 against 0.55) and competition (0.82 against 0.27), where the heuristic computes the score directly from the hours and competitor-count features.

**Where fine-tuning did not help:** `ft0012:feasibility`. Gold 1.0 (90 h needed, 36 h available), fine-tuned 5.0, heuristic 1.0. The model's own reason quotes both numbers and still calls it "a large margin", so it reads the numbers but does not compare them. It failed the same way on `ft0042` (140 h against 48 h) and `ft0017` (168 h against 120 h). We think the cause is the training data: 24 of its 41 feasibility examples are scored 5 and only 5 are scored 1 or lower, so the model learned that feasibility is usually 5. It needs more examples where the hours do not fit.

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
![Drift report: the sources and fallback share checks fired](screenshots/19a-drift-report-compose.png)

## 5. Platform and operations (1½ pages)

- **CI (every PR):**
  - ruff, mypy, shellcheck, schema-drift check;
  - 274 Python tests and 15 UI tests;
  - 15 Docker images, each scanned by Trivy;
  - kubeconform on 70 Kubernetes objects;
  - a retrieval-quality gate.

  ![A pull request approved with all checks passed](screenshots/02b-pr-approved-all-checks-passed.png)

  ![A deliberately failing test blocks the merge](screenshots/05-actions-failing-merge-blocked.png)
- **CD (Jenkins):** test → build → push → deploy → smoke test and NetworkPolicy test. A failure
  rolls back every deployment. A nightly job runs the eval against the baseline.
  [[Jenkins screenshots: a green pipeline, and a failed build with its rollback. Not captured yet.]]
- **Cluster:**
  - k3d with an HPA on the gateway (2–5 replicas at 70 % CPU);
  - default-deny NetworkPolicies in both directions (only M5 reaches the internet; each service
    accepts only its callers);
  - CronJobs for ingestion, analyst and drift;
  - requests and limits set from `kubectl top`. Measured example: `kb` idles at 360 to 620 MiB and was OOMKilled at its first limit of 768 MiB during the retrieval evaluation, so the limit is now 1536 MiB (request 512 MiB).

  ![kubectl top pods](screenshots/24-kubectl-top.png)

  ![Gateway autoscaler](screenshots/25-hpa.png)

  ![All pods running, rollout and rollback, NetworkPolicy test](screenshots/08-pods-running.png)

  ![Rolling update of verdict](screenshots/09a-rollout.png)

  ![Rollback of verdict and revision history](screenshots/09b-rollback.png)

  ![NetworkPolicy test passed](screenshots/10-netpol-test.png)
- **Observability:** an 18-panel Grafana dashboard and 5 alert rules. Central traces, and replay with exit codes.

  ![Grafana dashboard](screenshots/18a-grafana-dashboard.png)

  ![Prometheus alert rules](screenshots/18b-prometheus-alerts.png)

  ![Trace of one run](screenshots/17-trace.png)

  ![Replay of a real run gives the same verdict](screenshots/09c-replay-same-verdict.png)

## 6. Limitations and future work (½ page)

- The free Groq tier caps tokens per day, so a full evaluation takes several days. A paid tier or
  a local model would remove that.
- Product blurbs cluster weakly (low silhouette), so niches are broad.
- The heuristic fallback is rough; it exists to stay honest, not to be good.
- The fine-tuned model is trained on 300–400 examples. More examples would help most on
  feasibility, where the fine-tuned model fails to compare hours needed with hours available.
- The orchestrator is a single replica: it resumes runs after a restart, but it does not share
  work between replicas.

## 7. Team, process and AI use (½ page)

Contribution table: `docs/contributions.md`, matching `git shortlog -sne`. Member A (Usman) owns the verdict engine, orchestrator, validators, critic, ideation and the fine-tuned scorer; Member B (Rafay) owns the platform, tool layer, knowledge base, analyst, gateway and UI.

Process: `main` is protected (pull requests only, one approval, required checks), shown in `screenshots/01-protected-main.png`, and PR #4 merged with its checks passing (`screenshots/02a-pr-merged-12-checks.png`). [[The deliberate merge-conflict pull request: not captured yet; `screenshots/03-merge-conflict-terminal.png` is a local reproduction, not the GitHub page.]]
AI use: Claude Code wrote most of the first drafts of the code, the notebook and the documents; every use is in `docs/ai-usage-log.md`. What we checked by hand: the tests, the cluster behaviour, and the 60-example hand check. One place the AI was wrong and we caught it: its test setup failed on Windows (psycopg and the default ProactorEventLoop), and we added a selector-loop policy in `conftest.py`. Another: the teacher model often scored demand 0 when similar products were in the evidence, which the hand check corrected to 2.

## Appendix (does not count toward 10 pages, if allowed)

- The DDR index (0001–0014).
- Screenshots.
- `docs/OPERATIONS.md`.
