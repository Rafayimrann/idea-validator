"""M11 HTTP API: POST /verdict and POST /whatif. Stateless; rules come from the ConfigMap."""

from fastapi import HTTPException

from contracts import Verdict, VerdictRequest, WhatIfRequest
from svc_common.app import create_app
from verdict_svc.config import EngineConfig
from verdict_svc.engine import decide, decide_whatif

CONFIG = EngineConfig.load()


async def _ready() -> bool:
    return CONFIG is not None


app = create_app("verdict", ready_check=_ready)


@app.post("/verdict", response_model=Verdict)
async def verdict(req: VerdictRequest) -> Verdict:
    try:
        return decide(req, CONFIG)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@app.post("/whatif", response_model=Verdict)
async def whatif(req: WhatIfRequest) -> Verdict:
    try:
        return decide_whatif(req.request, req.changes, CONFIG)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@app.get("/config")
async def config() -> dict[str, object]:
    """Read-only view of the active rules, so the UI can show weights and thresholds."""
    return {
        "engine_version": CONFIG.engine_version,
        "weights_version": CONFIG.weights_version,
        "thresholds": CONFIG.thresholds.model_dump(),
        "weights": {g.value: {d.value: w for d, w in ws.items()} for g, ws in CONFIG.presets.items()},
    }
