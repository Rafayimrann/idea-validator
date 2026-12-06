#!/usr/bin/env bash
# Deploy (or update) the whole system on the current kubectl context.
#   ./scripts/deploy.sh <tag>            # images must already be in the registry (scripts/push-images.sh)
# Creates the Secret from .env, ConfigMaps from config/ and rubrics/, then applies k8s/base with the
# given image tag, waits for every rollout, and runs the seed job if the knowledge base is empty.
set -euo pipefail
# The first python that really runs: on Windows "python3" is often a Microsoft Store shortcut that only
# prints an install hint, so `command -v` alone picks the wrong one.
find_python() {
  local c
  for c in python3 python; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c "import sys" >/dev/null 2>&1; then echo "$c"; return; fi
  done
  echo "python not found: activate the virtual environment first" >&2; exit 1
}
cd "$(dirname "$0")/.."
TAG="${1:?usage: deploy.sh <image-tag>}"
NS=idea-validator
PULL_REGISTRY="${PULL_REGISTRY:-idea-registry:5005}"
ENV_FILE="${ENV_FILE:-.env}"
[ -f "$ENV_FILE" ] || { echo "missing $ENV_FILE (copy .env.example)"; exit 1; }
case "$ENV_FILE" in /*) ;; *) ENV_FILE="./$ENV_FILE" ;; esac   # `.` needs a path, not a bare name
set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a
: "${JWT_SECRET:?JWT_SECRET must be set in $ENV_FILE}"
POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-idea}"

kubectl apply -f k8s/base/namespace.yaml
kubectl -n "$NS" create secret generic idea-secrets \
  --from-literal=JWT_SECRET="$JWT_SECRET" \
  --from-literal=POSTGRES_PASSWORD="$POSTGRES_PASSWORD" \
  --from-literal=DATABASE_URL="postgresql+psycopg://idea:${POSTGRES_PASSWORD}@postgres:5432/idea" \
  --from-literal=GROQ_API_KEY="${GROQ_API_KEY:-}" \
  --from-literal=PRODUCTHUNT_TOKEN="${PRODUCTHUNT_TOKEN:-}" \
  --from-literal=GITHUB_TOKEN="${GITHUB_TOKEN:-}" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" create configmap verdict-config --from-file=verdict.yaml=config/verdict.yaml --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" create configmap budgets-config --from-file=budgets.yaml=config/budgets.yaml --dry-run=client -o yaml | kubectl apply -f -
# ConfigMap keys cannot contain "@": competition@v2.yaml is stored as competition_v2.yaml (the loaders accept both).
configmap_from_dir() {
  local args=() f
  for f in "$2"/*.yaml; do args+=("--from-file=$(basename "${f//@/_}")=$f"); done
  kubectl -n "$NS" create configmap "$1" "${args[@]}" --dry-run=client -o yaml | kubectl apply -f -
}
configmap_from_dir rubrics rubrics
configmap_from_dir prompts prompts
kubectl -n "$NS" create configmap app-config \
  --from-literal=SCORER_BACKEND="${SCORER_BACKEND:-auto}" \
  --from-literal=LLM_MODEL="${LLM_MODEL:-openai/gpt-oss-120b}" \
  --from-literal=LLM_BULK_MODEL="${LLM_BULK_MODEL:-openai/gpt-oss-20b}" \
  --from-literal=LLM_RPM="${LLM_RPM:-30}" \
  --from-literal=LLM_TPM="${LLM_TPM:-8000}" \
  --from-literal=LLM_REASONING_EFFORT="${LLM_REASONING_EFFORT-low}" \
  --from-literal=USER_AGENT="${USER_AGENT:-IdeaValidator-StudentProject/0.1}" \
  --dry-run=client -o yaml | kubectl apply -f -

IMAGES="gateway orchestrator verdict validators tools kb ui scouts ingestion analyst critic ideation trace scorer agenticops"
GEN=k8s/.generated
rm -rf "$GEN"; mkdir -p "$GEN/app" "$GEN/seed" "$GEN/eval"
images() {
  echo "images:"
  for n in $IMAGES; do
    echo "  - { name: $n, newName: $PULL_REGISTRY/$n, newTag: \"$TAG\" }"
  done
}
{ echo "resources: [../../base]"; images; } > "$GEN/app/kustomization.yaml"
cp k8s/jobs/seed.yaml "$GEN/seed/seed.yaml"
{ echo "namespace: $NS"; echo "resources: [seed.yaml]"; images; } > "$GEN/seed/kustomization.yaml"
cp k8s/jobs/eval.yaml "$GEN/eval/eval.yaml"   # applied by Jenkins' nightly job: kubectl apply -k k8s/.generated/eval
{ echo "namespace: $NS"; echo "resources: [eval.yaml]"; images; } > "$GEN/eval/kustomization.yaml"

kubectl apply -k "$GEN/app"
# ConfigMap changes do not restart pods by themselves: restart the ones that read them.
kubectl -n "$NS" rollout restart deploy/verdict deploy/validators deploy/tools deploy/orchestrator \
  deploy/analyst deploy/critic deploy/ideation >/dev/null
kubectl -n "$NS" rollout status statefulset/postgres --timeout=300s
for d in redis trace scorer gateway orchestrator verdict validators tools kb analyst critic ideation ui; do
  kubectl -n "$NS" rollout status "deploy/$d" --timeout=300s
done

CARDS=$(kubectl -n "$NS" exec deploy/kb -- python -c "import json,urllib.request;print(json.load(urllib.request.urlopen('http://localhost:8000/stats'))['cards_total'])" 2>/dev/null || echo 0)
if [ "$CARDS" = "0" ]; then
  echo "knowledge base is empty: running the seed job"
  kubectl -n "$NS" delete job seed --ignore-not-found
  kubectl apply -k "$GEN/seed"
  kubectl -n "$NS" wait --for=condition=complete job/seed --timeout=1800s
fi
# M13 monitoring (Prometheus + Grafana) in its own namespace
kubectl apply -f k8s/monitoring/monitoring.yaml >/dev/null   # creates the namespace first
kubectl -n monitoring get secret grafana-admin >/dev/null 2>&1 || kubectl -n monitoring create secret generic \
  grafana-admin --from-literal=password="${GRAFANA_ADMIN_PASSWORD:-$("$(find_python)" -c 'import secrets; print(secrets.token_hex(12))')}"
kubectl apply -k k8s/monitoring
kubectl -n "$NS" get pods
echo "deployed tag $TAG"
echo "Grafana: kubectl -n monitoring port-forward svc/grafana 3000:3000  (user admin, password in secret grafana-admin)"
