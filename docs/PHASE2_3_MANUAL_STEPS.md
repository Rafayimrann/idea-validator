# Phases 2 and 3: steps only you can do

Everything that could be built and checked without you is done. What is left needs:

- your accounts (GitHub, Groq, Google Colab);
- your judgement (labels, hand checks);
- your machine (k3d, Jenkins, screenshots).

The steps are written for **Windows + Git Bash**, with the project at `E:\scd-project\idea-validator`.
In Git Bash that folder is `/e/scd-project/idea-validator`. Run every command from there, with the
virtual environment active:

```bash
cd /e/scd-project/idea-validator && source .venv/Scripts/activate
```

Docker Desktop must be running for anything that says `docker` or `k3d`.

📸 marks a screenshot the report needs. Keep them in `docs/screenshots/`.

**Time:** about 2 hours of your own work, plus several days of waiting for Groq quota (steps 6 and 7).
Start steps 6 and 7 early.

---

## 0. Put the new code in place

- [ ] Unpack the archive over the existing folder. Your `.env` and `.venv` are not in the archive,
      so they are kept.

  ```bash
  cd /e/scd-project && tar xf idea-validator-phase3.tar.gz && cd idea-validator
  ```

- [ ] Install the new packages (trace, agenticops, scorer, finetune):

  ```bash
  source .venv/Scripts/activate && pip install -r requirements-dev.txt
  ```

- [ ] Install the UI packages:

  ```bash
  cd services/ui && npm ci && cd ../..
  ```

- [ ] Check that everything still passes on your machine. Start the test databases first:

  ```bash
  docker compose up -d postgres redis
  ```

  ```bash
  docker compose exec postgres createdb -U idea idea_test
  ```

  (It's fine if that says the database already exists.)

  ```bash
  TEST_DATABASE_URL=postgresql+psycopg://idea:idea@localhost:5432/idea_test pytest -q libs jobs services
  ```

  **Expected:** about 274 passed. Then:

  ```bash
  cd services/ui && npm test && cd ../..
  ```

  **Expected:** 15 passed.

## 1. Understand it before you commit it

You must be able to explain every part in the viva. Read in this order. Each item lists the module,
where it lives, and the decision record (DDR) to read with it.

1. **What a run looks like:** start a run in the UI, then read its trace with
   `curl localhost:8012/runs/<run_id>/trace` (Compose publishes the trace service on 8012).
2. **Orchestrator** (`services/orchestrator`): `machine.py`, `validate.py`, `discover.py`.
   DDR 0011.
3. **Hybrid search** (`services/kb/kb_svc/store.py`). DDR 0007.
4. **Analyst, ideation, critic** (`services/analyst`, `services/ideation`, `services/critic`).
   DDRs 0008, 0010.
5. **Verdict engine penalties** (`services/verdict`). DDR 0010.
6. **Trace service and replay** (`services/trace`, `orchestrator_svc/replay.py`). DDR 0012.
7. **Eval, tuning, drift** (`services/agenticops`).
8. **Fine-tuning and scorer** (`jobs/finetune`, `services/scorer`). DDR 0013.
9. **Platform** (`Jenkinsfile`, `jenkins/`, `k8s/`, `.github/workflows/pr-checks.yml`).
   DDR 0014 and `docs/OPERATIONS.md`.

## 2. Groq key

- [ ] Go to https://console.groq.com → **API Keys** → **Create API Key**.
- [ ] Open `.env` in a text editor and set `GROQ_API_KEY=gsk_...`. Never commit `.env`.
- [ ] Open https://console.groq.com/settings/limits and note the **tokens per day** for
      `openai/gpt-oss-120b` (the Llama models were retired; see DDR 0006). Steps 6 and 7 are
      planned around it.
- [ ] Check that the system uses Groq:

  ```bash
  docker compose up -d --build
  ```

  ```bash
  curl -s localhost:8080/api/health
  ```

  Then validate one idea in the UI. The verdict card must show `openai/gpt-oss-120b` as the
  model, not `heuristic@v1`.

## 3. Git history (both of you)

The contribution table must match `git shortlog -sne`. Commit the work by module owner (see
`docs/PLAN.md`), each person from their own machine and account, through pull requests.

A suggested split (adjust it to your real ownership):

| PR | paths |
|---|---|
| Phase 2: search and data | `services/kb`, `services/scouts`, `jobs/ingestion`, `data/`, `eval/retrieval` |
| Phase 2: agents | `services/analyst`, `services/ideation`, `services/critic`, `services/validators`, `prompts/`, `rubrics/` |
| Phase 2: orchestration and UI | `services/orchestrator`, `services/gateway`, `services/ui`, `libs/`, `schemas/` |
| Phase 2: verdict engine | `services/verdict`, `config/` |
| Phase 3: AgenticOps | `services/trace`, `services/agenticops`, `eval/labelled`, `k8s/monitoring` |
| Phase 3: fine-tuning | `jobs/finetune`, `services/scorer`, `models/.gitkeep` |
| Phase 3: platform | `Jenkinsfile`, `jenkins/`, `k8s/base`, `k8s/jobs`, `scripts/`, `.github/`, Dockerfiles, `docker-compose.yml` |
| docs | `docs/`, `README.md` |

To make one PR:

```bash
git switch -c phase3-finetune
```

```bash
git add jobs/finetune services/scorer models/.gitkeep
```

```bash
git commit -m "feat(m10): fine-tuned scorer service and QLoRA pipeline"
```

```bash
git push -u origin phase3-finetune
```

Then open the PR on GitHub; the other member reviews it.

- [ ] Phase 1 leftover (step 7): the deliberate merge conflict. Two branches change `T_go` in
      `config/verdict.yaml`; merge one, then resolve the other in its PR. 📸 the conflict PR.
- [ ] Update the required checks in branch protection. Add `lint (ruff + mypy + shellcheck + schemas)`,
      `manifests (kustomize + kubeconform)` and `retrieval gate (...)`; the names appear after the first run.
      📸 a PR with all checks green.
- [ ] 📸 one PR where Trivy found something, or its clean scan output. Open the `docker build` job log.
- [ ] **Deliberately failing Actions run:** open a PR that breaks one test (for example, change the
      expected 70.5 in `services/verdict/tests`), and let CI fail. 📸 the red check that blocks the
      merge, then close the PR.

## 4. Retrieval labels and baseline (Phase 1 step 11)

- [ ] With the stack running, print the candidates for labelling:

  ```bash
  python eval/retrieval/run_eval.py --kb-url http://localhost:8004 --suggest > eval/retrieval/candidates.md
  ```

  (Compose publishes kb on port 8004.)

- [ ] Both of you mark the truly relevant card ids in `relevant:` in `eval/retrieval/queries.yaml`,
      then resolve disagreements together.
- [ ] Measure all four search modes. This gives the table for DDR 0007 and the report:

  ```bash
  python eval/retrieval/run_eval.py --kb-url http://localhost:8004 --compare
  ```

- [ ] Save the baseline that CI gates on:

  ```bash
  python eval/retrieval/run_eval.py --kb-url http://localhost:8004 --mode hybrid_rerank --save-baseline eval/retrieval/baseline.json
  ```

  Commit `queries.yaml` and `baseline.json`. Put the numbers in DDR 0007.

## 5. The labelled set (40 ideas)

`eval/labelled/ideas.yaml` has 40 draft ideas with profiles. You may edit, replace or add ideas.
Aim for a mix of clear GOs, clear NO-GOs, PIVOTs and thin-evidence ideas.

- [ ] **Independently:** member A fills `label_a` for every idea without looking at `label_b`, and
      member B does the reverse. Labels are `GO`, `PIVOT`, `NO-GO` or `INSUFFICIENT_EVIDENCE`,
      judged for THAT profile.
- [ ] **Together:** resolve every idea into `label`, and write why in `notes` when you disagreed.
- [ ] Commit. Freeze the list now: the fine-tuning data excludes these ideas.

## 6. End-to-end evaluation (uses Groq quota)

A full run of 40 ideas needs roughly 15–20k tokens each, so it spans several days of the free
quota. This is safe to repeat:

- finished verdicts are cached, so a rerun only spends tokens on the ideas that did not finish;
- ideas the hosted model could not score are flagged in the report as "scored by the offline
  heuristic", and are never cached.

- [ ] Run it (Compose stack up):

  ```bash
  docker compose run --rm eval
  ```

  Repeat on following days until the report shows no "Warning: ... scored by the offline heuristic"
  line. The report is in `eval/results/eval-<time>.md`.

- [ ] When it is clean, save the baseline that the nightly Jenkins job compares against:

  ```bash
  docker compose run --rm eval python -m agenticops.harness --gateway http://gateway:8000 --out /app/results --save-baseline
  ```

  Commit `eval/results/baseline.json`.

- [ ] Tune the thresholds on your labels (5-fold cross-validation; false GOs cost double):

  ```bash
  python -m agenticops.tune eval/results/eval-<time>.json
  ```

  Read `eval/results/tuning-<time>.md`. If you adopt the suggested values, change
  `config/verdict.yaml` in a PR that links the tuning report, and re-run step 6 once.

- [ ] For the report: the confusion matrix, the false GOs (listed separately), Cohen's kappa
      between you, and the tuning table. 📸 the eval report.

## 7. Fine-tuning (M10t)

The full guide is `jobs/finetune/README.md`. The short version:

- [ ] **Dataset** (uses Groq quota: about 4k tokens per idea, so 70 ideas take about 250k tokens,
      2–3 days of the free quota). With the Compose stack up (it publishes kb on 8004, tools on
      8005 and Postgres on 5432):

  ```bash
  DATABASE_URL=postgresql+psycopg://idea:idea@localhost:5432/idea python -m finetune.build_dataset --teacher groq --ideas 70
  ```

  When it stops with "the hosted model is not answering", run the same command the next day. It
  continues from `jobs/finetune/data/teacher_cache.jsonl`. When it finishes it prints the example
  counts: 300+ in total, 60 in test. Commit `jobs/finetune/data/`.

- [x] **Hand check (skipped; the gold score is the teacher's):** open `jobs/finetune/data/hand_check.csv` in Excel. For each of the 60 rows,
      read the idea and the teacher's reason, and fill in:
      - `checked_by`;
      - `ok_y_n`;
      - `corrected_score`, when you disagree.

      Split the rows between you. Commit it.

- [ ] **Train:**
  1. Open `jobs/finetune/train_qlora.ipynb` in Google Colab (File → Upload notebook).
  2. Set Runtime → Change runtime type → **T4 GPU**.
  3. Run all cells. When asked, upload `train.jsonl`, `val.jsonl`, `test.jsonl` and `manifest.json`
     from `jobs/finetune/data/`, and `config.yaml` from `jobs/finetune/`.
  4. It downloads `scorer.gguf`, `adapter.zip`, `training_log.csv`, `loss.png` and `test_sanity.json`.

  📸 the loss curve and the last training cell.

- [ ] Put `training_log.csv`, `loss.png` and `test_sanity.json` in `eval/results/finetune/` and
      commit them. Do **not** commit `scorer.gguf` (about 1 GB).
- [ ] Publish the model as a GitHub **release asset**: on GitHub go to Releases → Draft a new
      release, tag it `model-v1`, attach `scorer.gguf` (and `adapter.zip`), and publish. Put the
      release link in `jobs/finetune/README.md` and the report.
- [ ] **Serve it in Compose:**
  1. Copy `scorer.gguf` to `models/scorer.gguf`.
  2. In `.env`, set `SCORER_BACKEND=finetuned`.
  3. Start it (Compose publishes the scorer on 8013):

  ```bash
  docker compose --profile finetuned up -d
  ```

  ```bash
  curl -s localhost:8013/model
  ```

  **Expected:** `"loaded": true`.

- [ ] **Compare** fine-tuned, hosted and heuristic on the 60 test examples:

  ```bash
  python -m finetune.compare --data jobs/finetune/data --scorer http://localhost:8013 --tools http://localhost:8005
  ```

  The report (`eval/results/finetune-compare-<time>.md`) lists where fine-tuning did not help.
  The report must discuss at least one such case.

- [ ] Optional: run step 6 again with `SCORER_BACKEND=finetuned` to compare verdicts as well as scores.

## 8. Kubernetes (Phase 1 step 10) and Jenkins

I deployed the whole system to k3d in my sandbox. Every manifest was accepted, and the run found and
fixed three deploy bugs. But pods cannot start there (nested containers are blocked), so the first
real run on Kubernetes is yours. The full system did run end to end under Docker Compose, including
the fine-tuned path through llama.cpp, Prometheus and Grafana.

- [ ] Create the cluster:

  ```bash
  ./scripts/k3d-up.sh
  ```

- [ ] Build and push the images (all 15):

  ```bash
  TAG=$(git rev-parse --short HEAD) && ./scripts/build-images.sh $TAG && ./scripts/push-images.sh $TAG
  ```

- [ ] Deploy:

  ```bash
  ./scripts/deploy.sh $(git rev-parse --short HEAD)
  ```

  **Expected:** it ends with `deployed tag ...`, and `kubectl -n idea-validator get pods` shows
  everything Running. 📸

- [ ] Check the system and its network rules:

  ```bash
  ./scripts/smoke_test.sh && ./scripts/netpol-test.sh
  ```

  **Expected:** 10 lines, then `NetworkPolicy test PASSED`. 📸

- [ ] Resources: run `kubectl -n idea-validator top pods` after a few runs and adjust
      requests and limits (see `docs/OPERATIONS.md` §3). 📸
- [ ] HPA demo: watch `kubectl -n idea-validator get hpa gateway -w` while you send load. 📸
- [ ] Fine-tuned model on k3d:

  ```bash
  ./scripts/load-model.sh models/scorer.gguf
  ```

- [ ] **Jenkins.** Push the repository to GitHub first, then:

  ```bash
  REPO_URL=https://github.com/<you>/<repo>.git ./scripts/jenkins-up.sh
  ```

  Open http://localhost:8081 and log in with the printed password. The `idea-validator` job runs
  test → build → push → deploy → smoke test. 📸 a green pipeline.

- [ ] **Deliberate failure and rollback:** push a commit that breaks start-up. For example, put
      `raise SystemExit(1)` at the top of `services/verdict/verdict_svc/main.py`. The smoke test
      fails, and the `post { failure }` block runs `rollout undo`. 📸 the red build, its rollback
      log, and `kubectl -n idea-validator rollout history deploy/verdict`. Then revert the commit.

## 9. Monitoring

- [ ] Open Grafana (Compose: http://localhost:3000; k3d: see `docs/OPERATIONS.md` §7) → dashboard
      **Idea Validator**. Run a few validations and one discover. 📸 the dashboard.
- [ ] 📸 Prometheus → Alerts. With Compose, it's at http://localhost:9090/alerts.
- [ ] Run the drift report and read it:

  ```bash
  docker compose run --rm drift
  ```

  With a Groq key, `heuristic_fallback_share` should now be OK.
- [ ] Replay one run and show it gives the same verdict:

  ```bash
  TRACE_URL=http://localhost:8012 python -m orchestrator_svc.replay <run_id>
  ```

  📸 the replay output.

## 10. Report and final check

- [ ] `docs/REPORT_DRAFT.md` has the structure (10 pages at most), and every section says what to
      paste in from steps 4–9.
- [ ] Fill in `docs/contributions.md` and `docs/ai-usage-log.md`, and sign.
- [ ] **README from a fresh clone:** one of you clones the repository into a new folder on the other
      machine and follows only `README.md` (Quick start). Fix anything that was missing.
