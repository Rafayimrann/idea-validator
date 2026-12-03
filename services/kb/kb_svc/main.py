"""M6 Knowledge Base API: POST /search, POST /index, GET /cards/{id}, GET /stats."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from contracts import IdeaCard, IndexRequest, IndexResponse, SearchRequest, SearchResponse
from ideadb.models import CardRow
from ideadb.session import db_ready, dispose, get_session
from kb_svc import store
from kb_svc.embedder import Embedder, make_embedder
from svc_common.app import create_app


class State:
    embedder: Embedder


state = State()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    state.embedder = make_embedder()
    yield
    await dispose()


app = create_app("kb", ready_check=db_ready, lifespan=lifespan)
Session = Annotated[AsyncSession, Depends(get_session)]


@app.post("/search", response_model=SearchResponse)
async def search(req: SearchRequest, session: Session) -> SearchResponse:
    items = await store.search(session, req, state.embedder)
    return SearchResponse(items=items, embed_model=state.embedder.name)


@app.post("/index", response_model=IndexResponse)
async def index(req: IndexRequest, session: Session) -> IndexResponse:
    return await store.index_cards(session, req.source, req.cards, state.embedder)


@app.get("/cards/{card_id}", response_model=IdeaCard)
async def card(card_id: str, session: Session) -> IdeaCard:
    row = await session.get(CardRow, card_id)
    if row is None:
        raise HTTPException(status_code=404, detail="card not found")
    return IdeaCard(
        id=row.id,
        name=row.name,
        summary=row.summary,
        problem=row.problem,
        customer=row.customer,
        niche_tags=row.niche_tags,
        stage=row.stage,
        funding_usd=row.funding_usd,
        source=row.source,
        url=row.url,  # type: ignore[arg-type]
        published_at=row.published_at,
        fetched_at=row.fetched_at,
        text=row.text,
    )


@app.get("/stats")
async def stats(session: Session) -> dict[str, object]:
    return await store.stats(session)
