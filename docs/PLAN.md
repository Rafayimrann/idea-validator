# Project plan

Three phases. Each ends with a working system on Kubernetes; later phases make each part better.

**Ownership (default, change it if you split differently).**
Member A: contracts, M11, M3, M9, M12, M8, M10/M10t. Member B: M14, M5, M4, M6i, M6, M7, M1 UI.
Shared: M2, M13, evaluation sets, report. Each reviews the other's PRs; both commit in every phase.

**Rules for the whole project.** Protected `main` (PRs only, 1 review, required checks); one issue per
PR; conventional commits; AI-usage log updated with every PR that used AI; never commit keys; every
LLM or tool call through an injectable client with a full trace record; every output validated against
`libs/contracts`; every service has `/health`, `/ready`, `/metrics`.

---

## Phase 1: Walking skeleton (weeks 1–4)

Goal: in a browser, through the Ingress on k3d: sign up → save profile → submit an idea → see a real
scored verdict card with evidence links.

| # | Work | Status |
|---|---|---|
| 1 | Repo layout, compose, `.env.example`, pre-commit (ruff, mypy, gitleaks) | Done. **You:** create the GitHub repo, protect `main`, merge-conflict PR, register Product Hunt/Reddit apps |
| 2 | Contracts incl. GateInputs, Run, RunEvent, Claim, Rubric; `schemas/*.json`; generated TS types; CI check | Done |
| 3 | M11 complete with tests (§5.4 example, gates, edges, sensitivity, what-if) | Done (59 tests) |
| 4 | M2 migrations: users, profiles (versioned), ideas, idea_versions, runs, run_events, verdicts, dimension_scores, traces_index, cards, card_sources, chunks, ingestion_runs | Done |
| 5 | M1 API: auth, profile, validate, runs, events, ideas, probes, metrics | Done |
| 6 | M5 `/fetch` (allow-list, User-Agent, politeness, cache, retry) and `/llm` connector | Done |
| 7 | Scouts HN + GitHub through M5; ingestion; 700 cards snapshot | Done |
| 8 | M6 vector search with filters; 20 retrieval queries + eval script | Done. **You:** label the relevant cards, record the baseline |
| 9 | Rubrics v1; M9 features + four scorers (LLM or heuristic), abstain without evidence | Done |
| 10 | M3 v0: persisted, resumable linear state machine with JSONL trace | Done |
| 11 | UI v0 with component tests | Done |
| 12 | 9 Dockerfiles (multi-stage, non-root, SHA tags); k8s manifests; k3d scripts; GitHub Actions | Done. **You:** run on k3d (`scripts/k3d-up.sh`, `deploy.sh`, `netpol-test.sh`) |

DDRs written: 0001 evidence independence, 0002 available hours, 0003 verdict-engine choices,
0004 pgvector in Postgres, 0005 scorer ownership.

## Phase 2: Make it smart (weeks 5–9)

Goal: U1–U8 work; Discover and Validate run with live progress; 3+ sources; Jenkins deploys on merge.

1. **Lock the labelled set first** (~40 ideas + profiles, labelled independently by both, then
   resolved). Excluded from all training data. Save the untuned "before" run as the baseline.
2. Data: Product Hunt (or Reddit) as source 3; M5 token buckets, robots.txt, back-off, sanitiser;
   scouts as CronJobs; content-hash idempotency; 12–24 month backfill; 1,500+ cards; snapshot; freshness and coverage.
3. M6 hybrid search: tsvector + pgvector, RRF, cross-encoder reranker; re-measure on the 20 queries;
   CI retrieval gate on a frozen fixture vs a stored baseline; hybrid-search DDR with before/after.
4. M7: clustering → LLM-named niches → monthly counts → slope → rising/flat/saturated → gap list.
5. Rubrics v2 (examples per level); computed features incl. competitor count, trend_growth; M9 scorers
   with `asyncio.gather`, timeouts, retries.
6. M12: claim check, `/check`, `/challenge`, input rail, approval above budget; §5.3 penalties applied in code.
7. M3 v1: WAITING_FOR_ANSWER / WAITING_FOR_APPROVAL, budgets, step cache by input hash, Challenge step
   in every Validate run; U5 asks only questions whose answer could flip the verdict; events via Redis pub/sub.
8. M8: Ideator → Gap Analyst → Skeptic → Critic, ≤3 rounds.
9. M1/M2: `/discover`, `/answer`, `/approve`, `/whatif` (v2), `/challenge`, SSE events, rate limiting,
   versioned Redis cache keys with visible hits.
10. UI: live agent panel, approval modal, Q&A, Challenge, what-if v2.
11. Fine-tuning dataset: 300+ examples, 60+ hand-checked (in test split), split by idea.
12. Jenkins (joined to the k3d network, kubeconfig as a credential, SCM polling); full NetworkPolicy
    incl. ingress rules; Trivy and kubeconform in Actions.

## Phase 3: Prove it (weeks 10–12)

1. M10t QLoRA (settings in repo, validation loss), merge, GGUF as a release asset; M10 `/score` with
   retry then hosted fallback; comparison table incl. one case where fine-tuning did not help.
2. M13: `POST /trace`, `GET /runs/{id}/trace`, replay command, budgets in M3 and M5, eval harness as a
   k8s Job, behaviour tests (invalid JSON, tool timeout, empty source, poisoned page), drift reports,
   Prometheus + Grafana.
3. Verdict tuning: before/after confusion matrix, false GOs reported separately, values in the ConfigMap.
4. UI: history, versions, six-dimension compare (U9), INSUFFICIENT EVIDENCE explanation (U10).
5. Platform: HPA on the gateway, requests/limits from `kubectl top`, rollout + rollback demo, Jenkins
   nightly eval vs baseline, deliberately failing Actions and Jenkins runs.
6. Report (≤10 pages), ≥3 DDRs, AI log, contribution table matching git history, README checked by a
   fresh clone.
