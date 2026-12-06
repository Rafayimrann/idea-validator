# syntax=docker/dockerfile:1.7
# M1 Web UI: static React build served by unprivileged nginx (port 8080, non-root).
# Build from the repository root:  docker build -f services/ui/Dockerfile -t ui:$(git rev-parse --short HEAD) .
FROM node:22.20.0-alpine AS build
WORKDIR /ui
COPY services/ui/package.json services/ui/package-lock.json ./
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi; \
    npm ci --no-audit --no-fund
COPY services/ui/ ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.29.3-alpine
USER root
ARG OS_UPGRADE=1
RUN if [ "$OS_UPGRADE" = 1 ]; then apk upgrade --no-cache; fi
USER 101
# The nginx template routes /api to $API_UPSTREAM (used by docker-compose, which has no Ingress).
# On Kubernetes the Ingress sends /api straight to the gateway, so that route is not used.
COPY services/ui/nginx.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /ui/dist /usr/share/nginx/html
ENV API_UPSTREAM=gateway:8000 NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
EXPOSE 8080
