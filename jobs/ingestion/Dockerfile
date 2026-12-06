# syntax=docker/dockerfile:1.7
# M6i ingestion job: python -m ingestion_job --input /data/raw --kb-url http://kb:8000
# Build from the repository root:  docker build -f jobs/ingestion/Dockerfile -t ingestion:$(git rev-parse --short HEAD) .
FROM python:3.12.16-slim AS build
WORKDIR /src
COPY libs/ libs/
COPY jobs/ingestion/ jobs/ingestion/
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca; fi; \
    pip install --no-cache-dir --prefix=/install libs/contracts libs/common jobs/ingestion

FROM python:3.12.16-slim
# Security fixes from Debian on top of the pinned base (Trivy fails the build on fixable HIGH/CRITICAL).
ARG OS_UPGRADE=1
RUN if [ "$OS_UPGRADE" = 1 ]; then apt-get update && apt-get upgrade -y --no-install-recommends \
      && rm -rf /var/lib/apt/lists/*; fi \
    && useradd --create-home --uid 10001 app && mkdir -p /app/traces && chown app /app/traces
WORKDIR /app
COPY --from=build /install /usr/local
COPY data/snapshot/ /app/snapshot/
ENV PYTHONUNBUFFERED=1
USER 10001
ENTRYPOINT ["python", "-m", "ingestion_job"]
CMD ["--input", "/app/snapshot"]
