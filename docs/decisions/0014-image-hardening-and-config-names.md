# 0014: OS package upgrade in images; Trivy gate; ConfigMap-safe file names

**Status:** Accepted (Phase 3). `ARG OS_UPGRADE`, `.github/workflows/pr-checks.yml`, `scripts/deploy.sh`.

**Context.**
- **Base images:** the pinned bases (`python:3.12.16-slim`, `nginx-unprivileged:1.29.3-alpine`)
  had fixable HIGH and CRITICAL CVEs in OpenSSL and zstd, plus 78 HIGH in the nginx Alpine
  packages. Trivy in CI should fail on those.
- **Config file names:** rubric and prompt files are named `name@vN.yaml`, and Kubernetes
  ConfigMap keys cannot contain `@`.

**Decision.**
- **Image hardening:**
  - Every runtime stage runs `apt-get upgrade` (Debian) or `apk upgrade` (Alpine) when
    `OS_UPGRADE=1` (the default), then drops to a non-root user.
  - CI builds each image and runs Trivy (`HIGH,CRITICAL`, fixable only, `.trivyignore` for
    reviewed exceptions).
  - `OS_UPGRADE=0` exists only for builds behind proxies that block package mirrors.
- **ConfigMap keys:** `deploy.sh` stores `competition@v2.yaml` as `competition_v2.yaml`. The
  rubric and prompt loaders accept both names and check the id inside each file, so the repository
  keeps the readable names.

**Why.**
- Upgrading inside the build fixes the CVEs today, without waiting for new base tags, and the pins
  still make builds repeatable at the base-image level.
- Renaming only at deploy time keeps the readable ids everywhere else.

**Cost.**
- Builds are not bit-for-bit repeatable: the same Dockerfile can pull newer patches next week.
  The CI scan is what keeps this safe.

**AI use.** Drafted with AI; decision ours.
