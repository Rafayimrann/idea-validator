"""App factory every service uses, so /health, /ready and /metrics behave the same everywhere."""

import json
import logging
import sys
import time
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

ReadyCheck = Callable[[], Awaitable[bool]]

REQUESTS = Counter("http_requests_total", "HTTP requests", ["service", "method", "path", "status"])
LATENCY = Histogram("http_request_seconds", "HTTP request latency", ["service", "path"])


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        return json.dumps(data)


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)


def create_app(
    service: str,
    version: str = "0.1.0",
    ready_check: ReadyCheck | None = None,
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]] | None = None,
    root_path_prefix: str = "",
) -> FastAPI:
    """Build a FastAPI app with the probes and metrics required on every service (Guide §3).

    /health: the process is alive (liveness probe). /ready: it can serve now, e.g. the database
    answers (readiness probe). /metrics: Prometheus text format.
    """
    setup_logging()
    app = FastAPI(title=service, version=version, lifespan=lifespan)
    p = root_path_prefix

    @app.middleware("http")
    async def metrics_mw(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        path = getattr(route, "path", "unmatched")
        REQUESTS.labels(service, request.method, path, str(response.status_code)).inc()
        LATENCY.labels(service, path).observe(time.perf_counter() - start)
        return response

    @app.get(f"{p}/health", tags=["ops"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": service, "version": version}

    @app.get(f"{p}/ready", tags=["ops"])
    async def ready() -> JSONResponse:
        ok = True
        if ready_check is not None:
            try:
                ok = await ready_check()
            except Exception:
                logging.getLogger(service).exception("ready check failed")
                ok = False
        return JSONResponse({"ready": ok, "service": service}, status_code=200 if ok else 503)

    @app.get(f"{p}/metrics", tags=["ops"])
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app
