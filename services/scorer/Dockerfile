# syntax=docker/dockerfile:1.7
# M10 Scorer: the fine-tuned model behind POST /score (the GGUF runs in a llama.cpp sidecar).
# Build from the repository root:  docker build -f services/scorer/Dockerfile -t scorer:$(git rev-parse --short HEAD) .
FROM python:3.12.16-slim AS build
WORKDIR /src
COPY libs/contracts libs/contracts
COPY libs/common libs/common
COPY services/scorer/ services/scorer/
# The optional "extra_ca" secret is only for builds behind a TLS-inspecting proxy; normal builds skip it.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --no-cache-dir --prefix=/install libs/contracts libs/common services/scorer

FROM python:3.12.16-slim
# Security fixes from Debian on top of the pinned base (Trivy fails the build on fixable HIGH/CRITICAL).
ARG OS_UPGRADE=1
RUN if [ "$OS_UPGRADE" = 1 ]; then apt-get update && apt-get upgrade -y --no-install-recommends \
      && rm -rf /var/lib/apt/lists/*; fi \
    && useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build /install /usr/local
ENV PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8000
CMD ["uvicorn", "scorer_svc.main:app", "--host", "0.0.0.0", "--port", "8000"]
