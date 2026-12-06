# syntax=docker/dockerfile:1.7
# M9 Validation agents (four scorers). Rubrics and prompts are baked in; ConfigMaps can override them.
# Build from the repository root:  docker build -f services/validators/Dockerfile -t validators:$(git rev-parse --short HEAD) .
FROM python:3.12.16-slim AS build
WORKDIR /src
COPY libs/ libs/
COPY services/validators/ services/validators/
# The optional "extra_ca" secret is only for builds behind a TLS-inspecting proxy; normal builds skip it.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --no-cache-dir --prefix=/install libs/contracts libs/common services/validators

FROM python:3.12.16-slim
# Security fixes from Debian on top of the pinned base (Trivy fails the build on fixable HIGH/CRITICAL).
ARG OS_UPGRADE=1
RUN if [ "$OS_UPGRADE" = 1 ]; then apt-get update && apt-get upgrade -y --no-install-recommends \
      && rm -rf /var/lib/apt/lists/*; fi \
    && useradd --create-home --uid 10001 app && mkdir -p /app/traces && chown app /app/traces
WORKDIR /app
COPY --from=build /install /usr/local
COPY rubrics/ /app/rubrics/
COPY prompts/ /app/prompts/
ENV RUBRICS_DIR=/app/rubrics PROMPTS_DIR=/app/prompts
ENV PYTHONUNBUFFERED=1 TRACE_DIR=/app/traces
USER 10001
EXPOSE 8000
CMD ["uvicorn", "validators_svc.main:app", "--host", "0.0.0.0", "--port", "8000"]
