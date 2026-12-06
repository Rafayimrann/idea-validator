"""M7 Niche and Trend Analyst API.

GET  /niches            the niche map (latest build), biggest first
GET  /niches/{id}       one niche with its monthly series and example cards
GET  /gaps              niches where demand outruns supply, best first
POST /match             nearest niches for a piece of text (the idea, or a profile's interests)
POST /build             rebuild now (normally a CronJob after ingestion)
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from analyst_svc.build import build
from contracts import (
    EmbedRequest,
    EmbedResponse,
    Gap,
    Niche,
    NicheMatch,
    NicheMatchRequest,
    NicheMatchResponse,
    NicheMonth,
)
from ideadb.models import CardNiche, GapRow, NicheRow, NicheStat
from ideadb.session import db_ready, dispose, get_session, session_factory
from svc_common.app import create_app
from svc_common.http import post_model
from svc_common.tools_client import ToolsClient


class State:
    http: httpx.AsyncClient
    kb_url: str
    tools: ToolsClient | None


state = State()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    state.http = httpx.AsyncClient(timeout=60.0)
    state.kb_url = os.environ.get("KB_URL", "http://kb:8000").rstrip("/")
    tools_url = os.environ.get("TOOLS_URL")
    state.tools = ToolsClient(tools_url, caller="analyst") if tools_url else None
    yield
    await state.http.aclose()
    if state.tools is not None:
        await state.tools.aclose()
    await dispose()


app = create_app("analyst", ready_check=db_ready, lifespan=lifespan)
Session = Annotated[AsyncSession, Depends(get_session)]


def to_niche(row: NicheRow, months: list[NicheStat] | None = None, examples: list[str] | None = None) -> Niche:
    return Niche(
        id=row.id,
        name=row.name,
        description=row.description,
        keywords=row.keywords,
        size=row.size,
        supply=row.supply,
        demand=row.demand,
        trend_slope=row.trend_slope,
        status=row.status,  # type: ignore[arg-type]
        label_source=row.label_source,  # type: ignore[arg-type]
        months=[
            NicheMonth(month=m.month, launches=m.launches, mentions=m.mentions, share=m.share)
            for m in sorted(months or [], key=lambda m: m.month)
        ],
        example_cards=examples or [],
    )


@app.get("/niches", response_model=list[Niche])
async def niches(s: Session, status: str | None = None) -> list[Niche]:
    stmt = select(NicheRow).order_by(NicheRow.size.desc())
    if status:
        stmt = stmt.where(NicheRow.status == status)
    return [to_niche(r) for r in (await s.execute(stmt)).scalars()]


@app.get("/niches/{niche_id}", response_model=Niche)
async def niche(niche_id: str, s: Session) -> Niche:
    row = await s.get(NicheRow, niche_id)
    if row is None:
        raise HTTPException(status_code=404, detail="niche not found")
    months = list((await s.execute(select(NicheStat).where(NicheStat.niche_id == niche_id))).scalars())
    examples = [
        r[0] for r in await s.execute(select(CardNiche.card_id).where(CardNiche.niche_id == niche_id).limit(10))
    ]
    return to_niche(row, months, examples)


@app.get("/gaps", response_model=list[Gap])
async def gaps(s: Session, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> list[Gap]:
    rows = await s.execute(
        select(GapRow, NicheRow.name)
        .join(NicheRow, NicheRow.id == GapRow.niche_id)
        .order_by(GapRow.score.desc())
        .limit(limit)
    )
    return [
        Gap(
            id=g.id,
            niche_id=g.niche_id,
            niche_name=name,
            title=g.title,
            description=g.description,
            evidence_ids=g.evidence_ids,
            demand=g.demand,
            supply=g.supply,
            score=g.score,
        )
        for g, name in rows
    ]


@app.post("/match", response_model=NicheMatchResponse)
async def match(req: NicheMatchRequest, s: Session) -> NicheMatchResponse:
    emb = await post_model(state.http, f"{state.kb_url}/embed", EmbedRequest(texts=[req.text]), EmbedResponse, "kb")
    qvec = emb.vectors[0]
    distance = NicheRow.centroid.cosine_distance(qvec)
    rows = await s.execute(select(NicheRow, (1 - distance).label("sim")).order_by(distance).limit(req.k))
    out = [NicheMatch(niche=to_niche(r), similarity=round(float(sim), 4)) for r, sim in rows]
    build_id = out[0].niche.id.split("_")[1] if out else None
    return NicheMatchResponse(matches=out, build_id=build_id)


@app.post("/build")
async def rebuild() -> dict[str, object]:
    r = await build(session_factory(), state.tools)
    return {"build_id": r.build_id, "cards": r.n_cards, "niches": r.n_niches, "noise": r.noise}
