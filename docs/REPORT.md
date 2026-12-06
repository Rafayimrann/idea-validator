# Idea Generator with Go / No-Go: project report

**Course:** CS4032 Software Construction and Development\
**Team:** Rafay (24I-3026) and Usman (24I-3031)\
**Repository:** https://github.com/Rafayimrann/idea-validator\
**Screenshots:** in the separate screenshots document; they are referred to below as *Screenshot 08* and so on.

## 1. Summary and changes from the given architecture

Students choose projects on gut feeling, and often pick ideas that already exist, that they cannot build in the time
they have, or that nobody needs. Our system gives an evidence-backed verdict, **GO, PIVOT, NO-GO or INSUFFICIENT
EVIDENCE**, with how stable that verdict is and what would make it GO. It can also *discover* ideas: agents propose ideas
from gaps in the market, a skeptic attacks them, a critic keeps only the objections that cite real evidence, and the
survivors are validated.

Two principles shape the design.

1. **Models produce evidence, rules produce verdicts.** Language models only score dimensions, and every score must cite
   evidence that was actually retrieved; otherwise the scorer abstains. A deterministic engine (M11) turns the scores
   into the verdict, using rules in a ConfigMap, so every verdict can be explained, tested and replayed.
2. **The system stays honest when parts fail.** Every model has a fallback, and the fallback is visible: the model name
   on each score, a "not cached" flag, a drift alert. Missing evidence means INSUFFICIENT EVIDENCE, never an invented
   score.

**Changes from the architecture in the description**, each with a decision record in `docs/decisions/`:

- The hosted model is Groq's free tier, `openai/gpt-oss-120b` (the Llama models we first used were retired) (0006).
- Vectors live in Postgres with pgvector, not in a separate vector store (0004).
- Niches use k-means, because HDBSCAN left 77 to 84 % of cards unassigned on our data (0008).
- Dev.to is the third source, because the evidence gate needs three independent platforms and Product Hunt needs a token that may never arrive; robots.txt is checked for every page we fetch, with only the official API hosts exempt (0009).
- A separate trace service (M13) records every call and supports replay (0012).
- The fine-tuned scorer runs as a llama.cpp sidecar in the scorer pod, with the hosted model as fallback (0013).

## 2. Modules and architecture

![Modules and data flow](figures/architecture.png)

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
| M9 validators | four scorers, six dimensions | versioned rubrics and prompts, features |
| M10 scorer | fine-tuned small model | QLoRA Qwen2.5-1.5B, llama.cpp |
| M11 verdict | the decision | gates, weights, penalties, sensitivity |
| M12 critic | keep only supported objections; input rail | evidence overlap + model judgement |
| M13 AgenticOps | traces, replay, eval, tuning, drift, dashboards | Prometheus, Grafana |
| M14 platform | CI/CD, cluster | GitHub Actions, Jenkins, k3d, kustomize |

## 3. Verdict design

**Order of decisions.** The engine applies, in this order: the evidence gate (at least 3 sources on 2 platforms), the
feasibility gate, the risk gate, missing scores (no evidence-backed score means INSUFFICIENT EVIDENCE), the duplicate
gate (a duplicate passes only if differentiation is at least 3), critic penalties (0.5 per accepted objection, at most
1.0 per dimension), the weighted score and confidence, the thresholds, a sensitivity check over 14 perturbations, and
finally what would make it GO. Penalties live in M11 and not in the scorers, so a scorer's score stays a pure judgement
of the evidence (decisions 0003 and 0010).

**Thresholds and weights** (`config/verdict.yaml`, a ConfigMap):

| Setting | Value |
|---|---|
| T_go / T_no | GO needs a score of at least 70 and no dimension below the floor; below 50 is NO-GO; between is PIVOT |
| floor | 1.5, for the first five dimensions (not learning) |
| minimum confidence | 0.5; below it the engine abstains |
| confidence | 0.7 × mean dimension confidence + 0.3 × min(1, sources / 5) |

| Goal | demand | competition | differentiation | feasibility | risk | learning |
|---|---|---|---|---|---|---|
| startup | 25 | 20 | 20 | 15 | 15 | 5 |
| portfolio | 15 | 15 | 15 | 25 | 10 | 20 |
| course project | 10 | 10 | 15 | 35 | 10 | 20 |

**Rubrics.** There is one versioned file per dimension (`rubrics/*@v2.yaml`) with an anchor for every score from 0 to 5
and six worked examples. A scorer returns a score, a confidence, evidence ids and a reason; a score with no retrieved
evidence behind it is rejected and the scorer abstains.

**Worked example.** Goal portfolio, scores demand 3.5, competition 2.0, differentiation 3.0, feasibility 4.0, risk 3.5,
learning 4.5, all gates passing. The weighted sum is 52.5 + 30 + 45 + 100 + 35 + 90 = 352.5, divided by 5 gives **70.5**,
above T_go = 70 with no floor breached, so the result is GO. Lowering the feasibility weight by 20 % (25 to 20, the
freed points shared by the others) gives about 69.9, so the verdict flips to PIVOT and the card says *GO, BORDERLINE*.
Raising competition from 2.0 to 3.0 (a less crowded segment) gives 73.5, and 73.1 under the same weight change, so it
becomes a stable GO. The first unit test reproduces the 70.5 result and the *BORDERLINE* flag.

**Tuning.** We evaluated the verdict on 40 labelled ideas (section 6) and grid-searched T_go, T_no, the floor and the
minimum confidence with 5-fold cross-validation, counting a false GO as twice as costly as any other error.

| | accuracy | macro F1 | false GOs | missed GOs |
|---|---|---|---|---|
| before (T_go 70) | 0.20 | 0.206 | 12 | 10 |
| after (T_go 77.5) | 0.25 | 0.259 | 9 | 11 |

Before tuning (rows are labels, columns are verdicts):

| label \ verdict | GO | PIVOT | NO-GO | INSUF |
|---|---|---|---|---|
| GO | 3 | 4 | 0 | 6 |
| PIVOT | 9 | 0 | 2 | 2 |
| NO-GO | 2 | 2 | 3 | 4 |
| INSUF | 1 | 0 | 0 | 2 |

After tuning:

| label \ verdict | GO | PIVOT | NO-GO | INSUF |
|---|---|---|---|---|
| GO | 2 | 5 | 0 | 6 |
| PIVOT | 6 | 3 | 2 | 2 |
| NO-GO | 2 | 2 | 3 | 4 |
| INSUF | 1 | 0 | 0 | 2 |

The tuner suggests raising T_go from 70 to 77.5, with the other three values unchanged; its cross-validated accuracy is
0.225 against 0.200 for the current configuration. **We kept T_go at 70.** Twenty of the 40 ideas in this run were scored
by the offline heuristic (section 6), so the gain describes a mixed system and not the real one.

## 4. Knowledge base

**Sources and size.** `data/snapshot/` holds **1,882 cards**: 900 Show HN, 282 Ask HN, 400 GitHub repositories and 300
Dev.to posts, from 4 feeds on 3 platforms, cut into about 3,500 chunks. Only public data is kept, every card keeps its
source URL, and every verdict links to it. The analyst groups the cards into **31 niches** with k-means; the silhouette
is low for every method we tried (0.012 to 0.026), which is why niches are broad.

**Retrieval.** Search combines vector and full-text search with reciprocal rank fusion, then a cross-encoder reranks.
We measured all four modes on 20 hand-labelled queries (Screenshot 20):

| mode | recall@5 | recall@10 | MRR |
|---|---|---|---|
| vector | 0.405 | 0.584 | 0.554 |
| keyword | 0.402 | 0.604 | 0.615 |
| hybrid (RRF) | 0.506 | 0.720 | 0.653 |
| hybrid + rerank | 0.540 | 0.834 | 0.629 |

Hybrid search beats either method alone. The reranker lifts recall@10 from 0.720 to 0.834 and recall@5 from 0.506 to
0.540, while MRR is slightly lower, so it finds more relevant cards but does not always put the first one on top. CI
rebuilds the index from the frozen snapshot and fails a pull request if recall@5 drops more than 0.02 below the baseline.

## 5. Fine-tuning

**Data.** The teacher is `openai/gpt-oss-120b` on Groq, scoring all six dimensions per call. We built **301 examples
from 52 ideas**, split by idea so no idea is in two splits: 208 train, 30 validation and 63 test. Ideas that look like
an idea in the labelled evaluation set are excluded, so that evaluation stays unseen. The prompt is exactly the one the
validators send (`scorer_single@v3`), with the rubric last so llama.cpp reuses its prompt cache.

**Hand check.** We checked 60 of the 63 test examples against the rubrics: 38 teacher scores were kept and 22 were
corrected (`jobs/finetune/data/hand_check.csv`, Rafay rows 1 to 30 and Usman rows 31 to 60). The main corrections:
demand scored 0 although similar products were in the evidence, feasibility above 1 when the hours needed exceed the
hours available, and scores that contradicted the teacher's own reason.

**Settings** (`jobs/finetune/config.yaml`). Qwen2.5-1.5B-Instruct held in 4-bit NF4; LoRA with r 16 and alpha 32 on every
attention and MLP projection; 3 epochs at a learning rate of 2e-4 with an effective batch of 16; loss counted only on
the reply; training on a Colab T4. The best checkpoint has a validation loss of 0.671 at step 39, and the training loss
fell from 1.166 to 0.466. The merged model is converted with llama.cpp build b6800 and served at Q8_0 (the Q4_K_M
export scored worse).

![Training and validation loss](../eval/results/finetune/loss.png)

**Comparison** on the 63 test examples (Screenshot 21). Gold is the hand-corrected score for 22 examples and the
teacher's score for the other 41.

| backend | usable replies | MAE | within 0.5 | within 1.0 | invented evidence ids | p50 latency |
|---|---|---|---|---|---|---|
| fine-tuned (1.5B, CPU) | 63/63 | 1.175 | 0.302 | 0.683 | 0 | 21.5 s |
| heuristic | 63/63 | 1.103 | 0.556 | 0.698 | n/a | n/a |

| dimension | fine-tuned MAE | heuristic MAE |
|---|---|---|
| demand | 1.545 | 3.136 |
| competition | 0.818 | 0.273 |
| differentiation | 0.727 | 0.727 |
| feasibility | 2.091 | 0.545 |
| risk | 1.250 | 1.500 |
| learning | 0.636 | 0.545 |

The hosted model could not be run on the test examples, because its daily token limit was used up, so the comparison is
between the fine-tuned model and the heuristic scorer. The fine-tuned model never invented an evidence id and always
returned valid JSON.

**The fine-tuned model is not better than the heuristic overall.** It is clearly better on demand, and level on
differentiation and learning, but worse on feasibility and competition, where the heuristic computes the score directly
from the hours and competitor-count features.

**Where fine-tuning did not help.** `ft0012:feasibility`: gold 1.0 (90 h needed, 36 h available), fine-tuned 5.0,
heuristic 1.0. The model's own reason quotes both numbers and still calls it "a large margin", so it reads the numbers
but does not compare them. It failed the same way on `ft0042` (140 h against 48 h) and `ft0017` (168 h against 120 h).
We think the cause is the training data: 24 of its 41 feasibility examples are scored 5 and only 5 are scored 1 or lower,
so the model learned that feasibility is usually 5. It needs more examples where the hours do not fit.

**The guardrail still holds.** With an untrained 0.5B model in the integration test, the scorer cited no evidence for
feasibility. The validators abstained on that dimension and the verdict became INSUFFICIENT EVIDENCE instead of a guessed
score (Screenshot 16).

## 6. AgenticOps results

**Traces and replay.** Every service writes trace records to M13. One validate run produced 31 records, one per step,
tool call and decision (Screenshot 17). Replaying a recorded run (`orchestrator_svc.replay`) re-executes it from the
trace with 0 divergences and the same verdict, PIVOT 66.5, STABLE (Screenshot 09c). Replay turns "the verdict changed"
into a diff.

**Evaluation harness.** The labelled set has 40 ideas, each with a student profile. Two label sets were drafted with AI
assistance, one judging market and product and one judging feasibility and risk, and both of us reviewed them and
resolved every disagreement. They agree on 22 of 40 ideas (0.55 raw), Cohen's kappa 0.358. Of the 18 disagreements, 16
were between neighbouring verdicts (GO against PIVOT in 9, PIVOT against NO-GO in 7), often on ideas where a free
product already exists. The final labels are 13 GO, 13 PIVOT, 11 NO-GO and 3 INSUFFICIENT EVIDENCE.

The latest full run (Screenshot 23): accuracy 0.20, macro F1 0.206, mean latency 77.3 s (p95 139.6 s) and 2,583 tokens
per run. **Twenty of the 40 ideas (L21 to L40) were scored partly by the offline heuristic**, because the hosted model's
daily token limit ran out during the run; the report flags those ideas and does not cache them. The results therefore
describe a degraded system. The 12 false GOs, the costly error, are L10, L14, L16, L17, L22, L26, L29, L31, L33, L34, L35
and L37. Eight of them (L22 to L37) are among the heuristic-scored ideas. The other four were scored by the hosted
model; we labelled them PIVOT because free or established products exist (L10, L14, L16) or the data source is missing
(L17), and the engine rated them GO.

**Drift.** The drift report compares the last 30 days with the 30 before (Screenshot 19). It flagged two checks: the
source mix shifted (PSI 0.359) and the heuristic fallback share was 0.557 with an LLM error rate of 0.742, which is
what the exhausted token limit looks like from the outside. Five Prometheus alert rules and an 18-panel Grafana
dashboard watch the same signals (Screenshots 18a and 18b).

**Behaviour under failure.** Tests inject invalid JSON from the model, a missing dimension, tool timeouts, empty sources
and a poisoned web page with hidden instructions. Each degrades visibly: a retry, a fallback, an abstention, or the
instructions stripped and counted. A verdict built on fallbacks is never cached, so the next run tries the model again.

## 7. Platform and operations

**CI (every pull request).** ruff, mypy, shellcheck and a schema-drift check; 274 Python tests and 15 UI tests; 15
Docker images, each scanned by Trivy; kubeconform on 70 Kubernetes objects; and the retrieval-quality gate. `main` is
protected: pull requests only, one approving review and required checks (Screenshots 01, 02a, 02b and 04). A
deliberately failing test turns the required check red and blocks the merge (Screenshot 05).

**CD.** The Jenkins pipeline in `Jenkinsfile` runs test, build, push, deploy, then a smoke test and the NetworkPolicy test,
and rolls back every deployment if a step fails; a nightly job runs the evaluation against the baseline. The Kubernetes
deployment itself, including the rollout and the rollback, is shown in Screenshots 09a and 09b; the Jenkins pipeline was
not run for this submission.

**Cluster.** k3d with an HPA on the gateway (2 to 5 replicas at 70 % CPU, Screenshot 25) and default-deny
NetworkPolicies in both directions: only M5 reaches the internet and each service accepts only its callers. The
NetworkPolicy test runs 10 checks and passes (Screenshot 10). CronJobs run ingestion, the analyst and the drift report.
All pods run with non-root users and read-only root filesystems where possible (Screenshot 08).

**Requests and limits** come from `kubectl top` measurements (Screenshot 24). Most services use under 160 MiB when idle.
The clearest case is `kb`: it idles at about 360 to 620 MiB, and was OOMKilled at its first limit of 768 MiB while the
retrieval evaluation ran all four modes, because the reranker adds memory under load. Its limit is now 1536 MiB with a
request of 512 MiB, and the same run finishes without a restart, peaking at 1534 MiB, so there is little headroom left.
The llama sidecar of the scorer needs about 2 GB at Q8_0.

## 8. Known limits and next steps

- The free Groq tier caps tokens per day, so a full evaluation needs several days. It ran out during our 40-idea
  evaluation, so half of that run used the heuristic fallback and the hosted-model row of the fine-tuning comparison is
  missing. A paid tier or a local model removes this; the first step after that is a clean re-run and a re-tune.
- The fine-tuned model is not better than the heuristic overall and fails on feasibility. More training examples where
  the hours do not fit, and a teacher distribution that is less skewed towards 5, are the next step.
- Product blurbs cluster weakly (low silhouette), so niches are broad.
- The heuristic fallback is rough; it exists to stay honest, not to be good.
- The Jenkins pipeline is defined but was not run for this submission.
- The orchestrator is a single replica: it resumes runs after a restart, but does not share work between replicas.

## 9. Team, process and AI use

**Team.** Member A (Usman, 24I-3031) owns the verdict engine, orchestrator, validators, critic, ideation and the
fine-tuned scorer; Member B (Rafay, 24I-3026) owns the platform, tool layer, knowledge base, analyst, gateway and UI.
Storage, AgenticOps, the evaluation sets and this report are shared. We each worked over 50 hours. The contribution
table matches `git shortlog` and is signed by both of us.

**Process.** Work is split into small branches with one purpose and conventional commit messages; every change reaches
`main` through a pull request with one review from the other member and passing checks. A deliberate merge conflict (two
branches changing `T_go` in `config/verdict.yaml`) is shown as a real `git merge` conflict in Screenshot 03.

**AI use.** We used Claude Code for most first drafts of the code, the notebook and the documents; every use is in
the AI-usage log. We checked the tests, the cluster behaviour and the 60-example hand check ourselves. Two places where
the AI was wrong and we caught it: its test setup failed on Windows (psycopg and the default ProactorEventLoop), and we
added a selector-loop policy in `conftest.py`; and the teacher model often scored demand 0 when similar products were in
the evidence, which the hand check corrected to 2.

## Appendix

The decision records 0001 to 0014 and the operations guide are supplied as separate documents, with the AI-usage log, the
contribution table and the screenshots.
