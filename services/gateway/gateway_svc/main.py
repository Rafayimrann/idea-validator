"""M1 API Gateway: the only public entrance. Business routes live under /api (the Ingress sends
/api to this service and everything else to the UI); probes and /metrics are at the root."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from gateway_svc.errors import DomainError
from gateway_svc.orchestrator_client import OrchestratorClient
from gateway_svc.ratelimit import Counters, middleware
from gateway_svc.routes import router
from gateway_svc.security import jwt_secret
from ideadb.session import db_ready, dispose
from svc_common.app import create_app


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    jwt_secret()  # fail fast at startup if the secret is missing
    client = httpx.AsyncClient()
    app.state.orchestrator = OrchestratorClient(client)
    yield
    await client.aclose()
    await dispose()


app = create_app("gateway", ready_check=db_ready, lifespan=lifespan)
app.include_router(router)
app.middleware("http")(middleware(Counters()))


@app.exception_handler(DomainError)
async def domain_error(_: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)
