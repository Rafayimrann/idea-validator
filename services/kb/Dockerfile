# syntax=docker/dockerfile:1.7
# M6 Knowledge Base. The embedding and reranker models are downloaded at build time so the pod needs no internet.
# Build from the repository root:  docker build -f services/kb/Dockerfile -t kb:$(git rev-parse --short HEAD) .
FROM python:3.12.16-slim AS build
WORKDIR /src
COPY libs/ libs/
COPY services/kb/ services/kb/
# The optional "extra_ca" secret is only for builds behind a TLS-inspecting proxy; normal builds skip it.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --no-cache-dir --prefix=/install libs/contracts libs/common libs/db services/kb
ENV FASTEMBED_CACHE_PATH=/models HF_HUB_DISABLE_XET=1
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export SSL_CERT_FILE=/run/secrets/extra_ca REQUESTS_CA_BUNDLE=/run/secrets/extra_ca; fi; \
    PYTHONPATH=/install/lib/python3.12/site-packages python -c "from fastembed import TextEmbedding; from fastembed.rerank.cross_encoder import TextCrossEncoder; TextEmbedding(\"BAAI/bge-small-en-v1.5\"); TextCrossEncoder(\"Xenova/ms-marco-MiniLM-L-6-v2\")"

FROM python:3.12.16-slim
# Security fixes from Debian on top of the pinned base (Trivy fails the build on fixable HIGH/CRITICAL).
ARG OS_UPGRADE=1
RUN if [ "$OS_UPGRADE" = 1 ]; then apt-get update && apt-get upgrade -y --no-install-recommends \
      && rm -rf /var/lib/apt/lists/*; fi \
    && useradd --create-home --uid 10001 app && mkdir -p /app/traces && chown app /app/traces
WORKDIR /app
COPY --from=build /install /usr/local
COPY --from=build --chown=10001 /models /models
ENV FASTEMBED_CACHE_PATH=/models HF_HUB_OFFLINE=1
ENV PYTHONUNBUFFERED=1 TRACE_DIR=/app/traces
USER 10001
EXPOSE 8000
CMD ["uvicorn", "kb_svc.main:app", "--host", "0.0.0.0", "--port", "8000"]
