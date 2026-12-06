"""M12 Critic and Guardrails API.

POST /challenge   keep only the objections that cite real evidence which supports them (Validate step 6, Discover)
POST /claim       U8: re-check one score's claim against its evidence -> defended or removed
POST /check       check arbitrary claims; evidence looked up in M6 by id
POST /rail        input rail: reject student text that tries to instruct the agents
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from prometheus_client import Counter

from contracts import (
    ChallengeRequest,
    ChallengeResponse,
    CheckRequest,
    CheckResponse,
    CheckResult,
    ClaimChallengeRequest,
    ClaimChallengeResponse,
    EvidenceItem,
    ObjectionVerdict,
    RailRequest,
    RailResponse,
)
from critic_svc.judge import ClaimToJudge, Critic
from svc_common.app import create_app
from svc_common.guardrails import injection_findings
from svc_common.tools_client import ToolsClient

OBJECTIONS = Counter("critic_objections_total", "Objections judged", ["outcome"])
RAIL_BLOCKS = Counter("critic_rail_blocked_total", "Student inputs blocked by the input rail")


class State:
    critic: Critic
    http: httpx.AsyncClient
    kb_url: str


state = State()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    tools_url = os.environ.get("TOOLS_URL")
    tools = ToolsClient(tools_url, caller="critic") if tools_url else None
    state.critic = Critic(tools)
    state.http = httpx.AsyncClient(timeout=30.0)
    state.kb_url = os.environ.get("KB_URL", "http://kb:8000").rstrip("/")
    yield
    await state.http.aclose()
    if tools is not None:
        await tools.aclose()


app = create_app("critic", lifespan=lifespan)


@app.post("/challenge", response_model=ChallengeResponse)
async def challenge(req: ChallengeRequest) -> ChallengeResponse:
    claims = [ClaimToJudge(o.objection_id, f"[{o.dimension.value}] {o.text}", o.evidence_ids) for o in req.objections]
    judged = await state.critic.judge(claims, req.evidence, req.run_id)
    verdicts = [ObjectionVerdict(objection_id=j.claim_id, accepted=j.supported, reason=j.reason) for j in judged]
    accepted_ids = {v.objection_id for v in verdicts if v.accepted}
    for v in verdicts:
        OBJECTIONS.labels("accepted" if v.accepted else "discarded").inc()
    return ChallengeResponse(
        verdicts=verdicts,
        accepted=[o for o in req.objections if o.objection_id in accepted_ids],
        model=state.critic.model,
    )


@app.post("/claim", response_model=ClaimChallengeResponse)
async def claim(req: ClaimChallengeRequest) -> ClaimChallengeResponse:
    s = req.score
    [j] = await state.critic.judge([ClaimToJudge("claim", s.reason, s.evidence_ids)], req.evidence, req.run_id)
    return ClaimChallengeResponse(
        dimension=s.dimension,
        outcome="defended" if j.supported else "removed",
        reason=j.reason,
        supporting_ids=[i for i in s.evidence_ids if i not in j.missing_ids] if j.supported else [],
    )


@app.post("/check", response_model=CheckResponse)
async def check(req: CheckRequest) -> CheckResponse:
    ids = sorted({i for c in req.claims for i in c.evidence_ids})
    evidence: list[EvidenceItem] = []
    if ids:
        r = await state.http.get(f"{state.kb_url}/chunks", params={"ids": ",".join(ids)})
        r.raise_for_status()
        evidence = [EvidenceItem.model_validate(x) for x in r.json()]
    judged = await state.critic.judge([ClaimToJudge(c.claim_id, c.text, c.evidence_ids) for c in req.claims], evidence)
    return CheckResponse(
        results=[
            CheckResult(claim_id=j.claim_id, supported=j.supported, reason=j.reason, missing_ids=j.missing_ids)
            for j in judged
        ]
    )


@app.post("/rail", response_model=RailResponse)
async def rail(req: RailRequest) -> RailResponse:
    findings = injection_findings(req.text)
    if findings:
        RAIL_BLOCKS.inc()
        return RailResponse(allowed=False, reasons=[f"instruction-like text: '{f}'" for f in findings[:3]])
    return RailResponse(allowed=True)
