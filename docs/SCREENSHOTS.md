# Screenshots

One line per image, in the order the assignment lists them. All images are in `docs/screenshots/`.

**How to read this page.** Most images are our own screenshots, taken from the running system and from
GitHub. Three are **rendered from real output** by a small script and are labelled that way here, in the
image title and in `docs/ai-usage-log.md`: 03, 21 and 23. A rendered image shows real text that a command or
report produced, drawn onto a picture. It is not a photo of a screen. The last section lists what was not captured.

## 1. Protected main and a pull request with required checks

![Branch protection rule created for main](screenshots/01-protected-main.png)

**01.** The branch protection rule on `main` was created: pull requests only, with required checks and one review.

![Pull request 4 merged with checks passed](screenshots/02a-pr-merged-12-checks.png)

**02a.** Pull request #4 (`phase2-3-platform`) merged into `main` by the other member, with its checks passed. The commits come from both members.

![Pull request approved, all checks passed](screenshots/02b-pr-approved-all-checks-passed.png)

**02b.** A pull request with its required approval and all 20 checks passed (the visible rows are the docker build and Trivy jobs, one per service).

## 2. The merge-conflict pull request

![Rendered: real git merge conflict](screenshots/03-merge-conflict-terminal.png)

**03.** Rendered from real output (not a GitHub page): merging our two branches `conflict-a` (`T_go: 72`) and `conflict-b` (`T_go: 68`) fails with `CONFLICT (content): Merge conflict in config/verdict.yaml`. The merge was done in a throwaway worktree and nothing was pushed.

## 3. A green and a failing GitHub Actions run

![Green docker build and Trivy job](screenshots/04-actions-green-docker-trivy.png)

**04.** A green Actions job: Docker build of the `ideation` image and a Trivy scan that fails on fixable HIGH or CRITICAL issues.

![Failing required check blocks the merge](screenshots/05-actions-failing-merge-blocked.png)

**05.** A failing run: the required `test (pytest, incl. verdict engine and DB)` check is red, and "Merging is blocked" until it passes and one review approves.

## 4. A green and a failing Jenkins run

Not captured. See the last section.

## 5. All pods running

![kubectl get pods](screenshots/08-pods-running.png)

**08.** All pods in namespace `idea-validator` are Running (the drift job shows Completed).

## 6. A rollout and a rollback

![Rolling update of the verdict deployment](screenshots/09a-rollout.png)

**09a.** `kubectl rollout restart` on `verdict`: the new pods come up one at a time and the old pod stops last, so there is no downtime.

![Rollback of the verdict deployment](screenshots/09b-rollback.png)

**09b.** `kubectl rollout undo` returns `verdict` to its earlier pods; the revision history is shown below the pods.

![Replay of a real run](screenshots/09c-replay-same-verdict.png)

**09c.** Replay of a recorded run (`orchestrator_svc.replay`): 0 divergences, and the recorded and replayed verdict are the same (PIVOT, 66.5, STABLE).

## 7. The NetworkPolicy test

![NetworkPolicy test](screenshots/10-netpol-test.png)

**10.** Only the tools service reaches the internet; gateway to kb, validators to postgres, gateway to scorer and scorer to the internet are blocked. The test ends with `NetworkPolicy test PASSED`.

## 8. The interface

![Discover form](screenshots/12-ui-discover-form.png)

**12.** The Discover page: a wish ("education") and how many ideas. This is the input form only; the results were not captured (see the last section).

![Verdict card, GO](screenshots/13-ui-verdict-card.png)

**13.** A verdict card: GO, STABLE, 75.5 of 100, confidence 64 %, the four gates and the six dimensions with evidence links. The scores on this card came from the offline heuristic (`heuristic@v1`), because the hosted model's daily token limit was used up.

![Challenge this score](screenshots/14-ui-challenge.png)

**14.** "Challenge" on the differentiation score: the critic removes the objection because the evidence does not support it.

![Insufficient evidence](screenshots/16-ui-insufficient-evidence.png)

**16.** INSUFFICIENT EVIDENCE: no evidence-backed score for demand and risk, so the engine does not guess. The gates still show.

What-if version 2 (shot 15) was not captured (see the last section).

## 9. A trace, the dashboard and a drift report

![Trace of one run](screenshots/17-trace.png)

**17.** The trace of one run (31 records): every step, tool call and decision. The four `llm_call` rows (steps 16, 18, 20, 22) show `tools returned 503` errors from the hosted model, after which the scorers fell back to the heuristic.

![Grafana dashboard](screenshots/18a-grafana-dashboard.png)

**18a.** The "Idea Validator" Grafana dashboard: requests per second and p95 latency by service, 5xx ratio, runs per hour.

![Prometheus alert rules](screenshots/18b-prometheus-alerts.png)

**18b.** The five Prometheus alert rules (all green): `HighServerErrorRate`, `ModelCallsFailing`, `RunsFailing`, `InjectionSpike`, `FineTunedScorerFallingBack`.

![Drift report](screenshots/19a-drift-report-compose.png)

**19.** The drift report from `docker compose run --rm drift`: `sources` and `heuristic_fallback_share` are flagged as SHIFTED. The fallback share of 0.557 and the LLM error rate of 0.742 are consistent with the hosted model's daily token limit being used up.

## 10. The retrieval result and the fine-tuning comparison

![Retrieval result](screenshots/20-retrieval-result.png)

**20.** Recall@5, recall@10 and MRR for vector, keyword, hybrid and hybrid with reranker (20 hand-written queries).

![Training and validation loss](screenshots/22a-loss-curve-colab.png)

**22.** Training and validation loss from the Colab run (T4): the best validation loss is 0.671 at step 39.

![Fine-tuning comparison](screenshots/21-finetune-comparison.png)

**21.** Rendered from real output: the fine-tuned scorer against the heuristic on the 63 test examples (22 gold scores hand-corrected): mean absolute error 1.175 against 1.103, share within 0.5 and within 1, usable replies, invented evidence ids, latency 21.5 s, and the examples where fine-tuning did not help. The hosted-model row is missing (Groq quota).

## Extras

![Evaluation report, degraded run](screenshots/23-eval-report-degraded.png)

**23.** Rendered from the real report file: the confusion matrix and false GOs of the 40-idea evaluation. **Twenty of the 40 ideas were scored by the offline heuristic** (hosted-model quota), so these numbers describe a degraded system and are not the final result.

![kubectl top pods](screenshots/24-kubectl-top.png)

**24.** Measured CPU and memory per pod, used to set requests and limits. `kb` is the largest at 624 MiB.

![Gateway autoscaler](screenshots/25-hpa.png)

**25.** The gateway autoscaler: 2 to 5 replicas at a 70 % CPU target; 2 replicas and 4 % load when idle.

![Colab download step](screenshots/22b-colab-download.png)

**22b.** The last Colab cell downloading `scorer.gguf`, `adapter.zip`, `training_log.csv`, `loss.png` and `test_sanity.json`.

## What was not captured

| Image | Why not | What to do |
|---|---|---|
| Jenkins green run (06) and failing run with its rollback (07) | Jenkins was not started: it deploys from `main` and would have replaced the running cluster with a version that lacks uncommitted changes | Commit and merge first, then `./scripts/jenkins-up.sh` |
| Merge-conflict pull request page (03, GitHub) | The conflicting pull requests were not opened. 03 above is a local reproduction | Open pull requests from `conflict-a` and `conflict-b` |
| Discover results (12) and what-if version 2 (15) | These runs need the hosted model, whose daily token limit was used up | Re-run after the quota resets |
| Verdict card with real model scores (13) | Same reason: the card shown is heuristic-scored | Re-run after the quota resets |
| Clean evaluation report (23) | 20 of 40 ideas fell back to the heuristic | Re-run the evaluation after the quota resets |
