# Idea Generator with Go / No-Go

A multi-agent system that helps a student choose a project. It collects real products from public
sources into a knowledge base, scores an idea on six dimensions with cited evidence, and a
deterministic **verdict engine** (not a language model) returns **GO, PIVOT, NO-GO or INSUFFICIENT
EVIDENCE**. Each verdict comes with its evidence, how stable it is, and what would make it GO.

It can also **discover** ideas: agents propose ideas from gaps in the market, a skeptic attacks them,
a critic keeps only the objections that cite real evidence, and the survivors are validated.

CS4032 Software Construction and Development, semester project. **Status: Phases 1–3 complete**
(see [what is left for us to do by hand](docs/PHASE2_3_MANUAL_STEPS.md)).

## Architecture

```
browser ──► Ingress ──/api──► gateway (M1) ──► orchestrator (M3) ──┬──► kb (M6) ◄── ingestion (M6i) ◄── scouts (M4)
               └──/───► ui (M1)      │                              ├──► analyst (M7: niches, trends, gaps)
                                     └──► critic (M12)              ├──► ideation (M8: ideator, gap analyst, skeptic)
                                                                    ├──► validators (M9) ──► scorer (M10: fine-tuned, llama.cpp)
                                                                    ├──► critic (M12)
                                                                    └──► verdict (M11)
   every model call and every web page ──► tools (M5) ──► internet    (the only pod allowed out)
   every service ──► trace (M13) ──► Postgres          Prometheus + Grafana scrape /metrics (M13)
   Postgres + pgvector, Redis (M2)                     eval harness, tuner, drift, replay (M13)
```

| Module | Where | What it does |
|---|---|---|
| Contracts | `libs/contracts` → `schemas/` → `services/ui/src/contracts.ts` | Every shared data shape (Pydantic → JSON Schema → TypeScript) |
| M1 gateway + UI | `services/gateway`, `services/ui` | Auth (argon2 + JWT), rate limits, validate/discover/history/compare/challenge/what-if; React UI with live progress (SSE) |
| M2 storage | `libs/db` | Postgres + pgvector, Alembic migrations 0001–0004, Redis caches |
| M3 orchestrator | `services/orchestrator` | Validate and Discover state machines: resumable, budgets, approval and question pauses, step and verdict caches, record/replay |
| M4 scouts | `services/scouts` | Hacker News (Show HN, Ask HN), GitHub, Dev.to, Product Hunt (optional), all through M5 |
| M5 tool layer | `services/tools` | `/fetch` (allow-list, robots.txt, budgets, cache, injection stripping) and `/llm` (Groq, rate-limited, token budgets) |
| M6 knowledge base | `services/kb`, `jobs/ingestion` | Chunking, bge-small embeddings, hybrid search (vector + keyword, RRF) with a cross-encoder reranker |
| M7 analyst | `services/analyst` | k-means niches, monthly trends (rising / flat / saturated), gaps |
| M8 ideation | `services/ideation` | Ideator, gap analyst and skeptic agents; up to 3 debate rounds |
| M9 validators | `services/validators` | Features + four scorers under versioned rubrics and prompts; clarifying questions; abstain without evidence |
| M10 scorer | `services/scorer`, `jobs/finetune` | QLoRA fine-tuned Qwen2.5-1.5B in a llama.cpp sidecar; hosted fallback; dataset builder, Colab notebook, comparison |
| M11 verdict engine | `services/verdict` | Gates, weighted score, critic penalties, confidence, thresholds, sensitivity (14 runs), what would make it GO |
| M12 critic | `services/critic` | Keeps only objections backed by evidence; "challenge this score"; input rail against prompt injection |
| M13 AgenticOps | `services/trace`, `services/agenticops`, `k8s/monitoring` | Central traces, replay, eval harness (confusion matrix, false GOs), threshold tuning, drift (PSI), dashboards, alerts |
| M14 platform | `.github/`, `Jenkinsfile`, `jenkins/`, `k8s/`, `scripts/` | CI (tests, types, Trivy, kubeconform, retrieval gate), Jenkins CD with rollback, 15 images, k3d, HPA, NetworkPolicies, CronJobs |

Design decisions: [`docs/decisions/`](docs/decisions/) (0001–0014). How to run it day to day:
[`docs/OPERATIONS.md`](docs/OPERATIONS.md). Plan: [`docs/PLAN.md`](docs/PLAN.md).

## Quick start (docker compose)

Needs Docker (Docker Desktop on Windows). About 10 minutes the first time.

```bash
cp .env.example .env
```

In `.env`:
- set `JWT_SECRET` (generate one with `python -c "import secrets; print(secrets.token_hex(32))"`);
- set `GROQ_API_KEY` (free at console.groq.com). Without it, the scorers use the offline heuristic,
  niches get keyword names, and Discover cannot debate.

```bash
docker compose up -d --build
```

```bash
docker compose run --rm seed
```

```bash
docker compose run --rm analyst-build
```

Open http://localhost:8080, sign up, save a profile, and validate an idea or discover some. Then run
the end-to-end check:

```bash
BASE_URL=http://localhost:8080 ./scripts/smoke_test.sh
```

Optional extras:

```bash
docker compose --profile monitoring up -d
```

That starts Grafana on http://localhost:3000 and Prometheus on http://localhost:9090.

```bash
docker compose --profile finetuned up -d
```

That serves the fine-tuned model. It needs `models/scorer.gguf` and `SCORER_BACKEND=finetuned`
(see [`jobs/finetune/README.md`](jobs/finetune/README.md)).

```bash
docker compose run --rm eval
```

That runs the labelled set through the whole system and writes the confusion matrix to `eval/results/`.

## Run on Kubernetes (k3d)

Needs Docker, [k3d](https://k3d.io) and kubectl.

```bash
./scripts/k3d-up.sh
```

```bash
TAG=$(git rev-parse --short HEAD) && ./scripts/build-images.sh $TAG && ./scripts/push-images.sh $TAG
```

```bash
./scripts/deploy.sh $(git rev-parse --short HEAD)
```

Open http://localhost:8080. Then check the system and its network rules:

```bash
./scripts/smoke_test.sh && ./scripts/netpol-test.sh
```

Scaling, rollback, logs, traces, replay, Grafana and troubleshooting are in
[`docs/OPERATIONS.md`](docs/OPERATIONS.md). Jenkins (`./scripts/jenkins-up.sh`, then
http://localhost:8081) runs test → build → push → deploy → smoke test on every change, and rolls
back if the smoke test fails.

## Develop locally without Docker

```bash
python3.12 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
```

```bash
docker compose up -d postgres redis
```

```bash
docker compose exec postgres createdb -U idea idea_test
```

```bash
export TEST_DATABASE_URL=postgresql+psycopg://idea:idea@localhost:5432/idea_test
```

```bash
pytest && ruff check . && ruff format --check . && mypy
```

```bash
cd services/ui && npm ci && npm test && npm run typecheck
```

Pre-commit hooks (ruff, mypy, gitleaks, schema check): `pre-commit install`.

After changing anything in `libs/contracts`, regenerate the schemas and the UI types (CI fails otherwise):

```bash
python -m contracts.export_schemas && (cd services/ui && npm run gen:types)
```

To run services by hand, use `uvicorn <pkg>.main:app --port N` and point each caller at the others
with the `*_URL` variables (`KB_URL`, `TOOLS_URL`, `ORCHESTRATOR_URL`, ...). The defaults are the
Compose and Kubernetes service names.

## Data

`data/snapshot/` holds 1,882 cards: 900 Show HN, 282 Ask HN, 400 GitHub repositories and 300 Dev.to
posts. The system does not depend on those sites being up. Refresh a source through M5:

```bash
python -m scouts_svc --source hackernews --limit 400 --out data/snapshot/hackernews.jsonl --tools-url http://localhost:8005
```

Only public data is kept (name, public text, public URL). Every card keeps its source URL, and every
verdict links to it.

## How the verdict is decided

Language models only produce evidence-backed scores. `services/verdict` turns them into a verdict by
fixed rules from [`config/verdict.yaml`](config/verdict.yaml), in this order:

1. evidence gate
2. feasibility gate
3. risk gate
4. missing scores
5. duplicate gate
6. critic penalties
7. weighted score and confidence
8. thresholds
9. sensitivity check (14 runs)
10. what would make it GO

The first unit test reproduces the worked example in the description (70.5 → GO, BORDERLINE). See
[`0003`](docs/decisions/0003-verdict-engine-decisions.md) and
[`0010`](docs/decisions/0010-critic-penalties-and-questions.md). Thresholds are tuned on the
labelled set with `python -m agenticops.tune` (5-fold cross-validation; false GOs cost more than
other errors).

## Repository layout

```
libs/        contracts (Pydantic), common (app factory, tracing, clients, guardrails), db (models, migrations)
services/    gateway, ui, orchestrator, scouts, tools, kb, analyst, ideation, validators, scorer,
             verdict, critic, trace, agenticops
jobs/        ingestion, finetune (dataset builder, QLoRA notebook, comparison)
config/      verdict rules, run budgets      rubrics/  prompts/  versioned, with an index each
eval/        labelled ideas, retrieval queries, results
k8s/         base manifests, jobs, monitoring (Prometheus, Grafana, alerts)
jenkins/     Jenkins image, plugins, configuration as code
scripts/     k3d, build, push, deploy, smoke, NetworkPolicy, Jenkins, model loading
schemas/     JSON Schema exported from libs/contracts
docs/        plan, decisions, operations, manual steps, report draft, AI-usage log
```
