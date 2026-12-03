# Idea Generator with Go / No-Go

A multi-agent system that helps a student choose a project. It collects ideas from public
sources into a knowledge base, scores an idea on six dimensions with evidence, and a deterministic
**verdict engine** (not a language model) returns **GO, PIVOT, NO-GO or INSUFFICIENT EVIDENCE**,
with the evidence behind it, how stable it is, and what would make it GO.

CS4032 Software Construction and Development, semester project. **Status: Phase 1 (walking skeleton).**

## Architecture (Phase 1)

```
browser ──► Ingress ──/api──► gateway (M1) ──► orchestrator (M3) ──► kb (M6) ◄── ingestion (M6i) ◄── scouts (M4)
               └──/───► ui (M1)                     │                                                  │
                                                    ├──► validators (M9) ──► tools (M5) ──► internet ◄─┘
                                                    └──► verdict (M11)        (only M5 may reach the internet)
        Postgres + pgvector, Redis (M2)      traces/<run_id>.jsonl (M13 seed)
```

| Module | Where | Phase 1 state |
|---|---|---|
| Contracts | `libs/contracts` → `schemas/*.json` → `services/ui/src/contracts.ts` | All shared data shapes; every service imports them |
| M1 API gateway | `services/gateway` | Register/login (argon2 + JWT), profile, `/validate`, runs, events, ideas; layered routes → services → repositories |
| M1 UI | `services/ui` | React + TypeScript: login, profile, idea form, live step list, verdict card |
| M2 storage | `libs/db` | Postgres + pgvector, Alembic migrations, Redis cache |
| M3 orchestrator | `services/orchestrator` | Linear Validate state machine, persisted and resumable, retries and timeouts, JSONL trace |
| M4 scouts | `services/scouts` | Hacker News (Algolia API) and GitHub REST, only through M5 |
| M5 tool layer | `services/tools` | `/fetch` (allow-list, User-Agent, politeness delay, cache, retries) and `/llm` (Anthropic) |
| M6 knowledge base | `services/kb` | Chunking (`card_x#c0`), bge-small embeddings, pgvector search with filters, idempotent indexing |
| M6i ingestion | `jobs/ingestion` | Validate, dedupe, index; seeds from `data/snapshot` (700 cards) |
| M9 validators | `services/validators` | Computed features + four scorers; hosted model or offline heuristic; abstains without evidence |
| M11 verdict engine | `services/verdict` | **Complete:** gates, score, confidence, thresholds, sensitivity, what-if (59 tests) |
| M14 platform | `.github/workflows`, `k8s/`, `scripts/`, Dockerfiles | CI checks, 9 images, Kubernetes manifests, k3d scripts |

Design decisions are in [`docs/decisions/`](docs/decisions/). The plan for all three phases is in
[`docs/PLAN.md`](docs/PLAN.md).

## Quick start (docker compose)

Needs Docker. About 10 minutes the first time (the knowledge-base image downloads the embedding model).

```bash
cp .env.example .env
```

Set `JWT_SECRET` in `.env` (generate one with `python -c "import secrets; print(secrets.token_hex(32))"`).
Optionally set `ANTHROPIC_API_KEY`; without it the scorers use the offline heuristic baseline.

```bash
docker compose up -d --build
```

```bash
docker compose run --rm seed
```

Open http://localhost:8080, sign up, save a profile, and validate an idea. Then try the end-to-end
check:

```bash
BASE_URL=http://localhost:8080 ./scripts/smoke_test.sh
```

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

Open http://localhost:8080 (the Ingress sends `/api` to the gateway and everything else to the UI).
Then check that only M5 can reach the internet:

```bash
./scripts/netpol-test.sh
```

Useful commands: `kubectl -n idea-validator get pods`, `kubectl -n idea-validator logs deploy/orchestrator`,
`kubectl -n idea-validator rollout undo deploy/gateway`.

## Develop locally without Docker

```bash
python3.12 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
```

```bash
docker compose up -d postgres redis
```

```bash
export TEST_DATABASE_URL=postgresql+psycopg://idea:idea@localhost:5432/idea_test
```

```bash
docker compose exec postgres createdb -U idea idea_test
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

Ports when running services by hand (`uvicorn <pkg>.main:app --port N`): gateway 8000,
orchestrator 8001, verdict 8002, validators 8003, kb 8004, tools 8005, UI dev server 5173.

## Data

`data/snapshot/` holds the Phase 1 card snapshot (400 Hacker News "Show HN" posts, 300 GitHub
repositories) so the system does not depend on those sites being up. Refresh it through M5:

```bash
python -m scouts_svc --source hackernews --limit 400 --out data/snapshot/hackernews.jsonl --tools-url http://localhost:8005
```

Only public data is kept (name, public text, public URL). Every card keeps its source URL and every
verdict links to it.

## How the verdict is decided

Language models only produce evidence-backed scores; `services/verdict` turns them into a verdict by
fixed rules from [`config/verdict.yaml`](config/verdict.yaml) (a ConfigMap on Kubernetes):
evidence gate → feasibility gate → risk gate → missing scores → duplicate gate → weighted score and
confidence → thresholds → sensitivity check (14 runs) → what would make it GO. The first unit test
reproduces the worked example in the description (70.5 → GO, BORDERLINE). See
[`docs/decisions/0003-verdict-engine-decisions.md`](docs/decisions/0003-verdict-engine-decisions.md).

## Repository layout

```
libs/        contracts (Pydantic), common (app factory, tracing, clients), db (models, migrations)
services/    gateway, ui, orchestrator, scouts, tools, kb, validators, verdict
jobs/        ingestion
config/      verdict rules        rubrics/   versioned scoring rubrics
eval/        retrieval queries and results
k8s/         base manifests, one-off jobs
scripts/     build, push, deploy, smoke and NetworkPolicy tests
schemas/     JSON Schema exported from libs/contracts
docs/        plan, decisions, AI-usage log
```
