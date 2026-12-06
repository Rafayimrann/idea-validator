# syntax=docker/dockerfile:1.7
# M3 Orchestrator. Budgets come from config/budgets.yaml (a ConfigMap in Kubernetes).
# Build from the repository root:  docker build -f services/orchestrator/Dockerfile -t orchestrator:$(git rev-parse --short HEAD) .
FROM python:3.12.16-slim AS build
WORKDIR /src
COPY libs/ libs/
COPY services/orchestrator/ services/orchestrator/
COPY services/scouts/ services/scouts/
# The optional "extra_ca" secret is only for builds behind a TLS-inspecting proxy; normal builds skip it.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --no-cache-dir --prefix=/install libs/contracts libs/common libs/db services/scouts services/orchestrator

FROM python:3.12.16-slim
# Security fixes from Debian on top of the pinned base (Trivy fails the build on fixable HIGH/CRITICAL).
ARG OS_UPGRADE=1
RUN if [ "$OS_UPGRADE" = 1 ]; then apt-get update && apt-get upgrade -y --no-install-recommends \
      && rm -rf /var/lib/apt/lists/*; fi \
    && useradd --create-home --uid 10001 app && mkdir -p /app/traces && chown app /app/traces
WORKDIR /app
COPY --from=build /install /usr/local
COPY config/budgets.yaml /app/config/budgets.yaml
ENV BUDGETS_CONFIG=/app/config/budgets.yaml
ENV PYTHONUNBUFFERED=1 TRACE_DIR=/app/traces
USER 10001
EXPOSE 8000
CMD ["uvicorn", "orchestrator_svc.main:app", "--host", "0.0.0.0", "--port", "8000"]
