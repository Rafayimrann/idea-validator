#!/usr/bin/env bash
# Start Jenkins next to the k3d cluster (Phase 2 step 12).
#   REPO_URL=https://github.com/<you>/<repo>.git ./scripts/jenkins-up.sh     then open http://localhost:8081
# * joins the k3d Docker network, so it reaches the API server (k3d-idea-serverlb:6443) and the Ingress
# * mounts the Docker socket: images are built by your Docker, pushed to the k3d registry (localhost:5005)
# * kubeconfig (rewritten for the k3d network) and your .env become Jenkins file credentials via JCasC
# * the pipeline job polls main every 2 minutes and runs the nightly eval at ~02:00
set -euo pipefail
cd "$(dirname "$0")/.."
CLUSTER="${CLUSTER:-idea}"
REPO_URL="${REPO_URL:?set REPO_URL to the clone URL of your repository (public, or with a read token)}"
PASS="${JENKINS_ADMIN_PASSWORD:-$(python3 -c 'import secrets; print(secrets.token_hex(8))' 2>/dev/null || python -c 'import secrets; print(secrets.token_hex(8))')}"
SECRETS="$PWD/.jenkins-secrets"   # git-ignored
mkdir -p "$SECRETS"
HOST_SECRETS="$SECRETS"
case "$(uname -s)" in
  MINGW*|MSYS*)   # Git Bash on Windows: keep /var/run/docker.sock and container paths as they are,
    export MSYS_NO_PATHCONV=1           # and give Docker a Windows path (E:/...) for the bind mounts
    HOST_SECRETS="$(cd "$SECRETS" && pwd -W)" ;;
esac
k3d kubeconfig get "$CLUSTER" | sed -E "s#server: https://[^:]+:[0-9]+#server: https://k3d-${CLUSTER}-serverlb:6443#" \
  > "$SECRETS/kubeconfig"
cp "${ENV_FILE:-.env}" "$SECRETS/idea-env"
docker build -t idea-jenkins:local jenkins/
docker rm -f idea-jenkins >/dev/null 2>&1 || true
# the socket's group, so the jenkins user may use Docker (0 on Docker Desktop)
SOCK_GID=$(docker run --rm -v /var/run/docker.sock:/s alpine stat -c %g /s)
docker run -d --name idea-jenkins --restart unless-stopped \
  --network "k3d-${CLUSTER}" -p 8081:8080 \
  --group-add "$SOCK_GID" \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v idea-jenkins-home:/var/jenkins_home \
  -v "$HOST_SECRETS/kubeconfig:/run/secrets/kubeconfig:ro" \
  -v "$HOST_SECRETS/idea-env:/run/secrets/idea-env:ro" \
  -e REPO_URL="$REPO_URL" -e JENKINS_ADMIN_PASSWORD="$PASS" \
  idea-jenkins:local >/dev/null
echo "Jenkins: http://localhost:8081  user admin  password $PASS"
echo "Job 'idea-validator' polls $REPO_URL (main) every 2 minutes."
