#!/usr/bin/env bash
# Create the local Kubernetes cluster: k3d (k3s in Docker) with a local image registry.
# k3s ships an embedded NetworkPolicy controller, so NetworkPolicies are enforced (Guide §4.3, §9.3),
# plus metrics-server (for `kubectl top` and the Phase 3 HPA) and Traefik as the Ingress controller.
#   ./scripts/k3d-up.sh        then open http://localhost:8080
set -euo pipefail
CLUSTER="${CLUSTER:-idea}"
REGISTRY_PORT="${REGISTRY_PORT:-5005}"
# K3D_EXTRA_ARGS: extra flags for `k3d cluster create`, e.g. an air-gap image volume on a machine without internet.
if k3d cluster list "$CLUSTER" >/dev/null 2>&1; then
  echo "cluster $CLUSTER already exists"
else
  k3d cluster create "$CLUSTER" \
    --agents 1 \
    --registry-create "idea-registry:0.0.0.0:${REGISTRY_PORT}" \
    -p "8080:80@loadbalancer" \
    ${K3D_EXTRA_ARGS:-} \
    --wait
fi
kubectl config use-context "k3d-$CLUSTER"
kubectl get nodes
echo "push images to localhost:${REGISTRY_PORT}/<name>:<tag>; pods pull them as idea-registry:${REGISTRY_PORT}/<name>:<tag>"
