# Phase 1: steps only you can do

Everything below needs your accounts, your machine or your judgement. Work through it in order.
Tick each box; several produce a required screenshot (marked 📸).

## 1. Review the code (you must be able to explain all of it)

Suggested reading order, about 2–3 hours:

- [ ] `libs/contracts/contracts/*.py`: every data shape. Then `schemas/` and `services/ui/src/contracts.ts` (both generated from it).
- [ ] `config/verdict.yaml` and `services/verdict/verdict_svc/engine.py`, then `services/verdict/tests/test_engine.py`.
      Check each rule against Description §5 and `docs/decisions/0003`. Change anything you disagree with.
- [ ] `services/validators/validators_svc/features.py`: the gate inputs. The constants (`RELEVANT_SIM`,
      `DUPLICATE_SIM`, component hours, blocker phrases) are first guesses: adjust them and record why.
- [ ] `services/orchestrator/orchestrator_svc/machine.py`: the state machine, retries, resume.
- [ ] `services/gateway/gateway_svc/`: routes → services → repositories.
- [ ] `services/tools/tools_svc/`: the only exit to the internet.
- [ ] `k8s/base/` and `scripts/deploy.sh`.
- [ ] Fill in your row in `docs/ai-usage-log.md` (what you changed after reviewing, and why).

## 2. GitHub repository and workflow

- [ ] Create a GitHub repository (private is fine; make sure the markers can open it). Add your partner.
- [ ] Push the code. Better for the contribution table: split it into several PRs by module owner
      (see the ownership in `docs/PLAN.md`), so the history shows both of you.
- [ ] Branch protection on `main` (Settings → Branches): require a pull request, 1 approval, no direct
      pushes, and these required status checks (they appear after the workflow has run once):
      `lint (ruff + mypy + shellcheck + schemas)`, `test (pytest, incl. verdict engine and DB)`,
      `ui (types, component tests, build)`, and the `docker build (...)` jobs. 📸 protected main + a PR with required checks
- [ ] Deliberate merge conflict: two branches edit the same lines (e.g. `T_go` in `config/verdict.yaml`),
      merge one, resolve the other in its PR. 📸 the merge-conflict PR
- [ ] One issue per task from now on, linked from its PR. Conventional commits.

## 3. Secrets and accounts

- [ ] `cp .env.example .env`, then set `JWT_SECRET` (`python -c "import secrets; print(secrets.token_hex(32))"`). Never commit `.env`.
- [ ] Needed from Phase 2: a free Groq API key in `GROQ_API_KEY` (console.groq.com → API Keys). Without
      it the scorers use the offline heuristic (the card shows `heuristic@v1` as the model).
      `LLM_MODEL` defaults to `openai/gpt-oss-120b` (see docs/decisions/0006).
- [ ] Optional: a GitHub personal access token (no scopes needed) in `GITHUB_TOKEN` for higher search limits.
- [ ] **Start now, it takes days:** register a Product Hunt developer app (source 3 in Phase 2), or a
      Reddit API app as the backup. YC has no official API: read its terms and robots.txt before using it.

## 4. Run it with docker compose

- [ ] `docker compose up -d --build`, then `docker compose run --rm seed`, then open http://localhost:8080.
- [ ] `BASE_URL=http://localhost:8080 ./scripts/smoke_test.sh` should end with `smoke test passed`.
- [ ] With an API key set: validate one idea and check that the scores show the model name instead of
      `heuristic@v1`, and that the run's cost is shown.

## 5. Run it on Kubernetes (k3d)

I could not run pods in my sandbox (nested containers are blocked there), so this has not been run end
to end yet. The images build, the manifests validate against Kubernetes 1.31 (kubeconform: 27 valid)
and the whole system runs under docker compose.

- [ ] Install k3d and kubectl, then `./scripts/k3d-up.sh`.
- [ ] `TAG=$(git rev-parse --short HEAD) && ./scripts/build-images.sh $TAG && ./scripts/push-images.sh $TAG`
- [ ] `./scripts/deploy.sh $TAG`, then open http://localhost:8080 (goes through the Ingress). 📸 all pods running (`kubectl -n idea-validator get pods`)
- [ ] `./scripts/netpol-test.sh` must print `NetworkPolicy test PASSED`. 📸 the NetworkPolicy test
- [ ] `BASE_URL=http://localhost:8080 ./scripts/smoke_test.sh`
- [ ] If something fails: `kubectl -n idea-validator describe pod <pod>` and `kubectl -n idea-validator logs <pod>`.
      Likely first issues: an image pull (check `push-images.sh` used the same tag) or memory limits.

## 6. Retrieval baseline (needs human judgement)

- [ ] Read the 20 queries in `eval/retrieval/queries.yaml`; change any you think are poor *before* labelling.
- [ ] Use `eval/retrieval/candidates.md` (or `python eval/retrieval/run_eval.py --suggest` against a
      running kb) and open the links. Put the truly relevant card ids in `relevant:` for each query.
      Both of you should label; resolve disagreements.
- [ ] Run `python eval/retrieval/run_eval.py --kb-url http://localhost:8004 --label vector-only` and keep
      `eval/results/retrieval-vector-only.json`. This is the "before" number for the Phase 2 hybrid-search DDR.

## 7. Before you start Phase 2

- [ ] Confirm or change the default ownership and timeline in `docs/PLAN.md`.
- [ ] Decide the labelled-set process (Phase 2 step 1) and freeze its idea list before building the fine-tuning data.

## Known limits of Phase 1 (planned for later phases)

- Validate is linear and the four scorers run one after another; no clarifying questions, approvals,
  challenge step or budgets yet (Phase 2).
- Retrieval is vector-only; 700 cards from 2 sources (Phase 2: hybrid + rerank, 3 sources, 1,500+ cards).
- The UI polls every 1.5 s; Phase 2 switches to SSE.
- No rate limiting on the gateway yet, and NetworkPolicy covers egress only (Phase 2 adds ingress rules).
- The offline heuristic scores are rough signals (e.g. interest matching is by exact word). They are the
  fallback and the Phase 3 baseline, not the intended scorer.
- Requests and limits are starting values; Phase 3 sets them from `kubectl top`.
