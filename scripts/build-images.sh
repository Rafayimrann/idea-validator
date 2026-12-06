#!/usr/bin/env bash
# Build every image, tagged by commit SHA (never only "latest").
#   ./scripts/build-images.sh                 # tag = short git SHA
#   REGISTRY=localhost:5005 ./scripts/build-images.sh abc1234
# Optional, only behind a TLS-inspecting proxy: EXTRA_CA=/path/to/ca.crt (passed as a build secret).
set -euo pipefail
cd "$(dirname "$0")/.."
TAG="${1:-$(git rev-parse --short HEAD 2>/dev/null || echo dev)}"
REGISTRY="${REGISTRY:-}"
PREFIX="${REGISTRY:+$REGISTRY/}"

# name -> Dockerfile
IMAGES=(
  "gateway:services/gateway/Dockerfile"
  "orchestrator:services/orchestrator/Dockerfile"
  "verdict:services/verdict/Dockerfile"
  "validators:services/validators/Dockerfile"
  "tools:services/tools/Dockerfile"
  "kb:services/kb/Dockerfile"
  "analyst:services/analyst/Dockerfile"
  "critic:services/critic/Dockerfile"
  "ideation:services/ideation/Dockerfile"
  "trace:services/trace/Dockerfile"
  "scorer:services/scorer/Dockerfile"
  "agenticops:services/agenticops/Dockerfile"
  "scouts:services/scouts/Dockerfile"
  "ingestion:jobs/ingestion/Dockerfile"
  "ui:services/ui/Dockerfile"
)
ONLY="${ONLY:-}"   # e.g. ONLY="gateway ui"

args=()
if [ -n "${EXTRA_CA:-}" ]; then args+=(--secret "id=extra_ca,src=$EXTRA_CA"); fi
# OS_UPGRADE=0 skips the apt/apk security upgrade (only for networks whose proxy breaks the package mirrors)
if [ -n "${OS_UPGRADE:-}" ]; then args+=(--build-arg "OS_UPGRADE=$OS_UPGRADE"); fi
if [ -n "${HTTPS_PROXY:-}" ]; then
  args+=(--network host --build-arg "HTTPS_PROXY=$HTTPS_PROXY" --build-arg "HTTP_PROXY=${HTTP_PROXY:-$HTTPS_PROXY}"
         --build-arg "NO_PROXY=${NO_PROXY:-localhost}")
fi

for entry in "${IMAGES[@]}"; do
  name="${entry%%:*}"; file="${entry#*:}"
  if [ -n "$ONLY" ] && [[ " $ONLY " != *" $name "* ]]; then continue; fi
  echo "==> ${PREFIX}${name}:${TAG}"
  docker build "${args[@]}" -f "$file" -t "${PREFIX}${name}:${TAG}" .
done
echo "built tag $TAG"
