#!/usr/bin/env bash
# Tag and push the images built by build-images.sh to the registry.
#   ./scripts/push-images.sh <tag>        (default registry: localhost:5005, the k3d registry)
set -euo pipefail
TAG="${1:?usage: push-images.sh <tag>}"
REGISTRY="${REGISTRY:-localhost:5005}"
for n in gateway orchestrator verdict validators tools kb ui scouts ingestion analyst critic ideation trace scorer agenticops; do
  docker tag "$n:$TAG" "$REGISTRY/$n:$TAG"
  docker push -q "$REGISTRY/$n:$TAG"
done
