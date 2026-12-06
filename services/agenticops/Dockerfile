# syntax=docker/dockerfile:1.7
# M13 AgenticOps jobs: eval harness, verdict tuning, drift report, replay.
# Default command runs the harness; the k8s Jobs and CronJobs pass their own command.
# Build from the repository root:  docker build -f services/agenticops/Dockerfile -t agenticops:$(git rev-parse --short HEAD) .
FROM python:3.12.16-slim AS build
WORKDIR /src
COPY libs/ libs/
COPY services/agenticops/ services/agenticops/
COPY services/critic/ services/critic/
COPY services/ideation/ services/ideation/
COPY services/orchestrator/ services/orchestrator/
COPY services/scouts/ services/scouts/
COPY services/validators/ services/validators/
COPY services/verdict/ services/verdict/
# The optional "extra_ca" secret is only for builds behind a TLS-inspecting proxy; normal builds skip it.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --no-cache-dir --prefix=/install libs/contracts libs/common libs/db services/scouts services/verdict services/validators services/critic services/ideation services/orchestrator services/agenticops

FROM python:3.12.16-slim
# Security fixes from Debian on top of the pinned base (Trivy fails the build on fixable HIGH/CRITICAL).
ARG OS_UPGRADE=1
RUN if [ "$OS_UPGRADE" = 1 ]; then apt-get update && apt-get upgrade -y --no-install-recommends \
      && rm -rf /var/lib/apt/lists/*; fi \
    && useradd --create-home --uid 10001 app && mkdir -p /app/traces /app/results && chown app /app/traces /app/results
WORKDIR /app
COPY --from=build /install /usr/local
COPY config/ /app/config/
COPY rubrics/ /app/rubrics/
COPY prompts/ /app/prompts/
COPY eval/ /app/eval/
ENV VERDICT_CONFIG=/app/config/verdict.yaml BUDGETS_CONFIG=/app/config/budgets.yaml RUBRICS_DIR=/app/rubrics PROMPTS_DIR=/app/prompts LABELLED_SET=/app/eval/labelled/ideas.yaml EVAL_OUT=/app/results
ENV PYTHONUNBUFFERED=1 TRACE_DIR=/app/traces
USER 10001
CMD ["python", "-m", "agenticops.harness"]
