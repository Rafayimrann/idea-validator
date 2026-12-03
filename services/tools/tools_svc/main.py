"""M5 Tool Layer API: POST /fetch and POST /llm. The only pod with internet egress."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from contracts import FetchRequest, FetchResponse, LLMRequest, LLMResponse
from svc_common.app import create_app
from tools_svc.fetcher import Cache, Fetcher, MemoryCache, NotAllowedError, RedisCache, UpstreamError
from tools_svc.llm import LLMClient, LLMRefusedError, LLMUnavailableError, make_client
from tools_svc.settings import get_settings

SETTINGS = get_settings()


class State:
    fetcher: Fetcher
    llm: LLMClient | None


state = State()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    cache: Cache = RedisCache(SETTINGS.redis_url) if SETTINGS.redis_url else MemoryCache()
    state.fetcher = Fetcher(SETTINGS, cache)
    state.llm = make_client(SETTINGS)
    yield
    await state.fetcher.client.aclose()


app = create_app("tools", lifespan=lifespan)


@app.post("/fetch", response_model=FetchResponse)
async def fetch(req: FetchRequest) -> FetchResponse:
    try:
        return await state.fetcher.fetch(req)
    except NotAllowedError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except UpstreamError as e:
        raise HTTPException(status_code=502, detail=f"upstream {e.status}: {e}") from e


@app.post("/llm", response_model=LLMResponse)
async def llm(req: LLMRequest) -> LLMResponse:
    if state.llm is None:
        raise HTTPException(status_code=503, detail="no hosted model configured (set ANTHROPIC_API_KEY)")
    try:
        return await state.llm.complete(req)
    except LLMRefusedError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except LLMUnavailableError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e


@app.get("/llm/status")
async def llm_status() -> dict[str, object]:
    return {"enabled": state.llm is not None, "provider": SETTINGS.llm_provider, "model": SETTINGS.llm_model}
