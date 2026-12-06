# Operations guide

How to run, watch, scale, roll back and debug the system on the local k3d cluster.
All commands run from the repository root in Git Bash (Windows) or any bash shell.
The namespace is `idea-validator`; monitoring is in `monitoring`.

```bash
NS=idea-validator
```

## 1. Deploy

```bash
./scripts/k3d-up.sh                       # once: cluster + local registry
./scripts/build-images.sh $(git rev-parse --short HEAD)
./scripts/push-images.sh  $(git rev-parse --short HEAD)
./scripts/deploy.sh       $(git rev-parse --short HEAD)
```

`deploy.sh` does the following:

- creates the Secret from `.env`, and the ConfigMaps from `config/`, `rubrics/` and `prompts/`;
- applies `k8s/base` with the new image tags and waits for every rollout;
- seeds the knowledge base if it is empty;
- installs Prometheus and Grafana.

Open the app at <http://localhost:8080>. In Jenkins the same steps run on every change (`Jenkinsfile`).

## 2. Is it healthy?

```bash
kubectl -n $NS get pods                          # all Running, READY n/n
kubectl -n $NS get hpa                           # gateway: current / target CPU, 2-5 replicas
kubectl -n $NS get cronjobs                      # ingest every 6 h, analyst weekly, drift weekly
./scripts/smoke_test.sh                          # register -> profile -> idea -> verdict
./scripts/netpol-test.sh                         # 10 NetworkPolicy checks, both directions
```

Every service has `/health` (liveness), `/ready` (readiness) and `/metrics` (Prometheus).

## 3. Resources (`kubectl top`)

```bash
kubectl top nodes
kubectl -n $NS top pods --sort-by=memory
kubectl -n $NS top pods --containers -l app=scorer   # scorer + llama sidecar separately
```

Requests and limits in `k8s/base/*.yaml` are starting values. After a few runs:

- set each **request** near the typical use you see here;
- set each **limit** at about 2× the peak.

The llama sidecar needs about 2 GB with a 1.5B Q8_0 model (about 1.3 GB at Q4_K_M, which scored worse).

Measured example (kb): about 360 to 620 MiB idle. The first limit (768 MiB) was too low: the kb pod was
OOMKilled twice while `eval/retrieval/run_eval.py --compare` ran all four search modes, because the
cross-encoder reranker adds memory under load. The limit is now 1536 MiB and the request 512 MiB.

## 4. Scaling

- **Gateway:** scaled by the HPA (2–5 replicas at 70 % CPU). To watch it, run
  `kubectl -n $NS get hpa gateway -w` while `hey` or `ab` loads `/api/health`.
- **Stateless services** (verdict, critic, trace): `kubectl -n $NS scale deploy/critic --replicas=3`.
- **Orchestrator:** stays at 1 replica. On start-up it resumes every unfinished run from its last
  completed step, and two replicas would both resume the same runs. A restart is safe: try
  `kubectl -n $NS delete pod -l app=orchestrator` during a run and watch it continue.
- **Scorer:** stays at 1, because its model volume is ReadWriteOnce.

## 5. Rolling update and rollback (demo for the report)

```bash
kubectl -n $NS rollout history deploy/verdict
# deploy a new tag (Jenkins does this on every push), then watch it roll:
kubectl -n $NS rollout status deploy/verdict
# something wrong? go back one revision:
kubectl -n $NS rollout undo deploy/verdict
kubectl -n $NS rollout status deploy/verdict
```

Deployments use `maxUnavailable: 0, maxSurge: 1`, so the old pods serve until the new ones are ready.

Jenkins rolls back automatically: if the smoke test or the NetworkPolicy test fails after a deploy,
the `post { failure }` block runs `rollout undo` on every deployment. To demonstrate it, push a
commit that breaks `/ready` (for example, make `verdict` exit at start-up) and screenshot the
failed build and the rollback.

## 6. Logs, traces and replay

```bash
kubectl -n $NS logs deploy/orchestrator --since=10m | grep run_abc       # JSON logs
kubectl -n $NS logs deploy/scorer -c llama --tail=50                     # model server
kubectl -n $NS port-forward svc/trace 8012:8000 &
curl -s localhost:8012/runs/<run_id>/summary                             # tokens and latency by agent
TRACE_URL=http://localhost:8012 python -m orchestrator_svc.replay <run_id>                       # same verdict?
TRACE_URL=http://localhost:8012 python -m orchestrator_svc.replay <run_id> --recompute verdict   # with today's M11
```

Replay exit codes:

| code | meaning |
|---|---|
| 0 | identical run |
| 1 | diverged; each difference is listed |
| 2 | the run cannot be replayed (records missing) |

## 7. Monitoring

```bash
kubectl -n monitoring port-forward svc/grafana 3000:3000 &
kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.password}' | base64 -d; echo
```

Open <http://localhost:3000> (user `admin`), then the **Idea Validator** dashboard. It has 18 panels:

- request rate, errors and latency per service;
- runs by status, step latency, step failures;
- model calls, tokens per run, cache hits;
- search latency, gateway rate limiting, traced errors by agent;
- M10: which backend answered, model latency, rejected replies.

Alerts (Prometheus → Alerts) are defined in `k8s/monitoring/alerts.yml`:

| alert | fires when |
|---|---|
| HighServerErrorRate | a service fails more than 5 % of requests for 5 minutes |
| ModelCallsFailing | more than 20 % of model calls fail (scorers fall back to the heuristic) |
| RunsFailing | more than 3 runs fail in 30 minutes |
| InjectionSpike | many instruction-like passages are stripped from fetched pages |
| FineTunedScorerFallingBack | more than half of M10 calls are not answered by the fine-tuned model |

With Compose instead of k3d, run `docker compose --profile monitoring up -d` and open Grafana on
port 3000 and Prometheus on port 9090.

## 8. Scheduled jobs

| CronJob | schedule (UTC) | what |
|---|---|---|
| ingest-* | `17 */6 * * *` | scouts fetch new cards, ingestion indexes them |
| analyst-build | `41 3 * * 1` | rebuild the niche map and trends |
| drift | `23 4 * * 0` | drift report (PSI on sources, tags, verdict mix, models) |

To run one now: `kubectl -n $NS create job --from=cronjob/drift drift-now`. The nightly eval Job
(`k8s/jobs/eval.yaml`) is started by Jenkins' nightly build.

## 9. Fine-tuned model

```bash
./scripts/load-model.sh ~/Downloads/scorer.gguf     # copies into the volume, restarts, prints /model
# then SCORER_BACKEND=finetuned in .env and ./scripts/deploy.sh <tag>
```

`/model` shows `loaded: true` and how many calls each backend answered. Without a model, every
call goes to the hosted fallback, and Grafana shows it.

## 10. Troubleshooting

| symptom | cause / fix |
|---|---|
| pods `ImagePullBackOff` | image not pushed: `./scripts/push-images.sh <tag>`; pods pull from `idea-registry:5005` |
| every verdict says model `heuristic@v1` | no `GROQ_API_KEY` in `.env` (or the key is invalid): check `kubectl -n $NS logs deploy/tools` |
| `429` from Groq in the tools logs | free-tier limit; M5 waits and retries. Lower `LLM_RPM`/`LLM_TPM` in `.env` if it persists |
| run stuck in `WAITING_FOR_ANSWER` / `WAITING_FOR_APPROVAL` | the run is waiting for the student; answer or approve in the UI |
| validators fall back with `timeout` while `SCORER_BACKEND=finetuned` | the model is too slow on this CPU: give the llama container more CPU, or raise `SCORER_TIMEOUT_S` (below the orchestrator's 180 s step limit) |
| `deploy.sh: syntax error` reading `.env` | a value with spaces or brackets must be in double quotes (see `USER_AGENT` in `.env.example`) |
| eval/drift with Compose: `Permission denied` on `eval/results` (Linux) | run them with `HOST_UID=$(id -u)` |
| NetworkPolicy test fails on `tools -> internet` | the cluster has no internet egress (corporate proxy?); the other checks still count |
