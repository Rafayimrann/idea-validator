"""M5 Tool Layer API: POST /fetch and POST /llm. The only pod with internet egress."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from contracts import FetchRequest, FetchResponse, LLMRequest, LLMResponse
from svc_common.app import create_app
from tools_svc.fetcher import BudgetExceededError, Fetcher, NotAllowedError, UpstreamError
from tools_svc.llm import LLMBudgetError, LLMRefusedError, LLMService, LLMUnavailableError, make_client
from tools_svc.settings import get_settings
from tools_svc.store import KV, MemoryKV, RedisKV

SETTINGS = get_settings()


class State:
    fetcher: Fetcher
    llm: LLMService | None


state = State()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    kv: KV = RedisKV(SETTINGS.redis_url) if SETTINGS.redis_url else MemoryKV()
    state.fetcher = Fetcher(SETTINGS, kv)
    client = make_client(SETTINGS)
    state.llm = LLMService(client, kv, SETTINGS) if client is not None else None
    yield
    await state.fetcher.client.aclose()


app = create_app("tools", lifespan=lifespan)


@app.post("/fetch", response_model=FetchResponse)
async def fetch(req: FetchRequest) -> FetchResponse:
    try:
        return await state.fetcher.fetch(req)
    except NotAllowedError as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except BudgetExceededError as e:
        raise HTTPException(status_code=402, detail=str(e)) from e
    except UpstreamError as e:
        raise HTTPException(status_code=502, detail=f"upstream {e.status}: {e}") from e


@app.post("/llm", response_model=LLMResponse)
async def llm(req: LLMRequest) -> LLMResponse:
    if state.llm is None:
        raise HTTPException(status_code=503, detail="no hosted model configured (set GROQ_API_KEY)")
    try:
        return await state.llm.complete(req)
    except LLMBudgetError as e:
        raise HTTPException(status_code=402, detail=str(e)) from e
    except LLMRefusedError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except LLMUnavailableError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e


@app.get("/llm/status")
async def llm_status() -> dict[str, object]:
    return {
        "enabled": state.llm is not None,
        "provider": SETTINGS.llm_provider,
        "model": SETTINGS.llm_model,
        "limits": {"rpm": SETTINGS.llm_rpm, "tpm": SETTINGS.llm_tpm},
    }


@app.get("/usage/{run_id}")
async def usage(run_id: str) -> dict[str, object]:
    """Tokens and pages a run has used so far (M3 reads this for its budget tracker)."""
    kv = state.fetcher.kv
    tokens = int(await kv.get(f"budget:tokens:{run_id}") or 0)
    pages = int(await kv.get(f"budget:pages:{run_id}") or 0)
    return {"run_id": run_id, "tokens": tokens, "pages": pages}
