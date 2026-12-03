#!/usr/bin/env bash
# Deploy (or update) the whole system on the current kubectl context.
#   ./scripts/deploy.sh <tag>            # images must already be in the registry (scripts/push-images.sh)
# Creates the Secret from .env, ConfigMaps from config/ and rubrics/, then applies k8s/base with the
# given image tag, waits for every rollout, and runs the seed job if the knowledge base is empty.
set -euo pipefail
cd "$(dirname "$0")/.."
TAG="${1:?usage: deploy.sh <image-tag>}"
NS=idea-validator
PULL_REGISTRY="${PULL_REGISTRY:-idea-registry:5005}"
ENV_FILE="${ENV_FILE:-.env}"
[ -f "$ENV_FILE" ] || { echo "missing $ENV_FILE (copy .env.example)"; exit 1; }
set -a; . "./$ENV_FILE"; set +a
: "${JWT_SECRET:?JWT_SECRET must be set in $ENV_FILE}"
POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-idea}"

kubectl apply -f k8s/base/namespace.yaml
kubectl -n "$NS" create secret generic idea-secrets \
  --from-literal=JWT_SECRET="$JWT_SECRET" \
  --from-literal=POSTGRES_PASSWORD="$POSTGRES_PASSWORD" \
  --from-literal=DATABASE_URL="postgresql+psycopg://idea:${POSTGRES_PASSWORD}@postgres:5432/idea" \
  --from-literal=ANTHROPIC_API_KEY="${ANTHROPIC_API_KEY:-}" \
  --from-literal=GITHUB_TOKEN="${GITHUB_TOKEN:-}" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" create configmap verdict-config --from-file=verdict.yaml=config/verdict.yaml --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" create configmap rubrics --from-file=rubrics/ --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" create configmap app-config \
  --from-literal=SCORER_BACKEND="${SCORER_BACKEND:-auto}" \
  --from-literal=LLM_MODEL="${LLM_MODEL:-claude-opus-5-5}" \
  --from-literal=LLM_EFFORT="${LLM_EFFORT:-low}" \
  --from-literal=USER_AGENT="${USER_AGENT:-IdeaValidator-StudentProject/0.1}" \
  --dry-run=client -o yaml | kubectl apply -f -

GEN=k8s/.generated
rm -rf "$GEN"; mkdir -p "$GEN/app" "$GEN/seed"
images() {
  echo "images:"
  for n in gateway orchestrator verdict validators tools kb ui scouts ingestion; do
    echo "  - { name: $n, newName: $PULL_REGISTRY/$n, newTag: \"$TAG\" }"
  done
}
{ echo "resources: [../../base]"; images; } > "$GEN/app/kustomization.yaml"
cp k8s/jobs/seed.yaml "$GEN/seed/seed.yaml"
{ echo "namespace: $NS"; echo "resources: [seed.yaml]"; images; } > "$GEN/seed/kustomization.yaml"

kubectl apply -k "$GEN/app"
# ConfigMap changes do not restart pods by themselves: restart the ones that read them.
kubectl -n "$NS" rollout restart deploy/verdict deploy/validators deploy/tools >/dev/null
kubectl -n "$NS" rollout status statefulset/postgres --timeout=300s
for d in redis gateway orchestrator verdict validators tools kb ui; do
  kubectl -n "$NS" rollout status "deploy/$d" --timeout=300s
done

CARDS=$(kubectl -n "$NS" exec deploy/kb -- python -c "import json,urllib.request;print(json.load(urllib.request.urlopen('http://localhost:8000/stats'))['cards_total'])" 2>/dev/null || echo 0)
if [ "$CARDS" = "0" ]; then
  echo "knowledge base is empty: running the seed job"
  kubectl -n "$NS" delete job seed --ignore-not-found
  kubectl apply -k "$GEN/seed"
  kubectl -n "$NS" wait --for=condition=complete job/seed --timeout=600s
fi
kubectl -n "$NS" get pods
echo "deployed tag $TAG"
