"""M6 storage: idempotent indexing and vector search over pgvector.

Indexing is keyed by URL. Same URL + same content hash -> skipped; same URL + new content ->
updated and re-chunked. Re-running ingestion therefore never adds duplicates.
"""

import asyncio
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from contracts import EvidenceItem, IdeaCard, IndexResponse, SearchRequest
from ideadb.models import CardRow, CardSource, Chunk, IngestionRun
from kb_svc.chunking import chunk_card, content_hash
from kb_svc.embedder import Embedder, Reranker

MAX_CHUNKS_PER_CARD = 2  # keep evidence diverse: at most two chunks from one card per search
QUOTE_CHARS = 400


def _row_values(card: IdeaCard, h: str) -> dict[str, object]:
    return {
        "id": card.id,
        "name": card.name,
        "summary": card.summary,
        "problem": card.problem,
        "customer": card.customer,
        "niche_tags": card.niche_tags,
        "stage": card.stage,
        "funding_usd": card.funding_usd,
        "source": card.source,
        "url": str(card.url),
        "content_hash": h,
        "published_at": card.published_at,
        "fetched_at": card.fetched_at,
        "text": card.text,
    }


async def index_cards(session: AsyncSession, source: str, cards: list[IdeaCard], embedder: Embedder) -> IndexResponse:
    run = IngestionRun(source=source)
    session.add(run)
    added = updated = skipped = n_chunks = 0
    seen_urls: set[str] = set()
    for card in cards:
        url = str(card.url)
        if url in seen_urls:
            skipped += 1
            continue
        seen_urls.add(url)
        h = content_hash(card)
        existing = (await session.execute(select(CardRow).where(CardRow.url == url))).scalar_one_or_none()
        if existing is not None and existing.content_hash == h:
            skipped += 1
            continue
        if existing is not None:
            card = card.model_copy(update={"id": existing.id})  # keep the id evidence already cites
            for k, v in _row_values(card, h).items():
                setattr(existing, k, v)
            await session.execute(delete(Chunk).where(Chunk.card_id == existing.id))
            updated += 1
        else:
            clash = await session.get(CardRow, card.id)
            if clash is not None:  # same id from a different URL: never overwrite another card
                skipped += 1
                continue
            session.add(CardRow(**_row_values(card, h)))
            added += 1
        await session.flush()
        await session.execute(
            insert(CardSource)
            .values(card_id=card.id, platform=card.source, url=url, fetched_at=card.fetched_at)
            .on_conflict_do_nothing()
        )
        pieces = chunk_card(card)
        # CPU-bound: off the event loop, so /health and /ready still answer while a batch embeds
        vectors = await asyncio.to_thread(embedder.embed_passages, [t for _, _, t in pieces])
        for (chunk_id, idx, t), vec in zip(pieces, vectors, strict=True):
            session.add(
                Chunk(
                    chunk_id=chunk_id,
                    card_id=card.id,
                    idx=idx,
                    text=t,
                    embedding=vec,
                    embed_model=embedder.name,
                    source=card.source,
                    published_at=card.published_at,
                )
            )
        n_chunks += len(pieces)
    run.added, run.updated, run.skipped, run.chunks = added, updated, skipped, n_chunks
    run.finished_at = datetime.now(UTC)
    await session.commit()
    return IndexResponse(added=added, updated=updated, skipped=skipped, chunks=n_chunks)


RRF_K = 60  # standard constant: dampens the effect of rank differences at the top
CANDIDATES = 40  # how many results each retriever contributes before merging
RERANK_TOP = 30  # how many merged candidates the cross-encoder re-orders
_WORD = re.compile(r"[a-z0-9]+")


@dataclass
class Hit:
    chunk: Chunk
    name: str
    url: str
    sim: float  # cosine similarity to the query
    rank: float = 0.0


def rrf_merge(*ranked_lists: list[str]) -> dict[str, float]:
    """Reciprocal Rank Fusion: score(d) = sum over lists of 1 / (RRF_K + rank). Pure function."""
    scores: dict[str, float] = {}
    for lst in ranked_lists:
        for i, key in enumerate(lst):
            scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + i + 1)
    return scores


def or_query(text_: str) -> str:
    """Words joined with OR for to_tsquery. Natural-language queries rarely match every word, so AND
    (plainto_tsquery) finds almost nothing; ranking with ts_rank_cd rewards chunks matching more words."""
    words = [w for w in _WORD.findall(text_.lower()) if len(w) > 1][:30]
    return " | ".join(words)


def _filtered(stmt: Select[Any], req: SearchRequest) -> Select[Any]:
    f = req.filters
    if f.sources:
        stmt = stmt.where(Chunk.source.in_(f.sources))
    if f.date_from:
        stmt = stmt.where(Chunk.published_at >= f.date_from)
    if f.date_to:
        stmt = stmt.where(Chunk.published_at <= f.date_to)
    if f.niches:
        stmt = stmt.where(CardRow.niche_tags.op("?|")(text(":niches").bindparams(niches=f.niches)))
    return stmt


async def _vector(session: AsyncSession, req: SearchRequest, qvec: list[float], embed_model: str, n: int) -> list[Hit]:
    distance = Chunk.embedding.cosine_distance(qvec)
    stmt = (
        select(Chunk, CardRow.name, CardRow.url, (1 - distance).label("sim"))
        .join(CardRow, CardRow.id == Chunk.card_id)
        .where(Chunk.embed_model == embed_model)
    )
    stmt = _filtered(stmt, req).order_by(distance).limit(n)
    return [Hit(c, name, url, float(sim)) for c, name, url, sim in (await session.execute(stmt)).all()]


async def _keyword(session: AsyncSession, req: SearchRequest, qvec: list[float], embed_model: str, n: int) -> list[Hit]:
    q = or_query(req.query)
    if not q:
        return []
    tsq = func.to_tsquery("english", q)
    rank = func.ts_rank_cd(Chunk.tsv, tsq)
    stmt = (
        select(Chunk, CardRow.name, CardRow.url, (1 - Chunk.embedding.cosine_distance(qvec)).label("sim"))
        .join(CardRow, CardRow.id == Chunk.card_id)
        .where(Chunk.embed_model == embed_model, Chunk.tsv.op("@@")(tsq))
    )
    stmt = _filtered(stmt, req).order_by(rank.desc()).limit(n)
    return [Hit(c, name, url, float(sim)) for c, name, url, sim in (await session.execute(stmt)).all()]


async def search(
    session: AsyncSession, req: SearchRequest, embedder: Embedder, reranker: Reranker | None = None
) -> list[EvidenceItem]:
    """vector: pgvector cosine. keyword: Postgres full-text search. hybrid: both, merged with RRF.
    hybrid_rerank: hybrid, then the top RERANK_TOP re-ordered by a cross-encoder.
    Every item keeps `score` = cosine similarity, which the gate features rely on."""
    qvec = await asyncio.to_thread(embedder.embed_query, req.query)
    mode = req.mode if (req.mode != "hybrid_rerank" or reranker is not None) else "hybrid"
    pool = max(CANDIDATES, req.k * 4)
    hits: list[Hit]
    if mode == "vector":
        hits = await _vector(session, req, qvec, embedder.name, pool)
        for h in hits:
            h.rank = h.sim
    elif mode == "keyword":
        hits = await _keyword(session, req, qvec, embedder.name, pool)
        for i, h in enumerate(hits):
            h.rank = 1.0 / (RRF_K + i + 1)
    else:
        vec = await _vector(session, req, qvec, embedder.name, pool)
        kw = await _keyword(session, req, qvec, embedder.name, pool)
        by_id = {h.chunk.chunk_id: h for h in [*kw, *vec]}
        fused = rrf_merge([h.chunk.chunk_id for h in vec], [h.chunk.chunk_id for h in kw])
        hits = sorted(by_id.values(), key=lambda h: fused[h.chunk.chunk_id], reverse=True)
        for h in hits:
            h.rank = fused[h.chunk.chunk_id]
        if mode == "hybrid_rerank" and reranker is not None and hits:
            top = hits[:RERANK_TOP]
            scores = await asyncio.to_thread(reranker.score, req.query, [h.chunk.text for h in top])
            for h, sc in zip(top, scores, strict=True):
                h.rank = sc
            hits = sorted(top, key=lambda h: h.rank, reverse=True) + hits[RERANK_TOP:]

    now = datetime.now(UTC)
    per_card: dict[str, int] = {}
    items: list[EvidenceItem] = []
    for h in hits:
        c = h.chunk
        if per_card.get(c.card_id, 0) >= MAX_CHUNKS_PER_CARD:
            continue
        per_card[c.card_id] = per_card.get(c.card_id, 0) + 1
        items.append(
            EvidenceItem(
                evidence_id=c.chunk_id,
                card_id=c.card_id,
                card_name=h.name,
                quote=c.text[:QUOTE_CHARS],
                source=c.source,
                url=h.url,  # type: ignore[arg-type]
                published_at=c.published_at,
                retrieved_at=now,
                score=round(h.sim, 4),
                rank_score=round(h.rank, 6),
            )
        )
        if len(items) >= req.k:
            break
    return items


async def stats(session: AsyncSession) -> dict[str, object]:
    """Coverage numbers: cards and chunks per source, newest card date."""
    rows = (
        await session.execute(
            select(CardRow.source, func.count(), func.max(CardRow.published_at)).group_by(CardRow.source)
        )
    ).all()
    n_chunks = (await session.execute(select(func.count()).select_from(Chunk))).scalar_one()
    return {
        "cards_by_source": {r[0]: r[1] for r in rows},
        "newest_by_source": {r[0]: r[2].isoformat() if r[2] else None for r in rows},
        "cards_total": sum(r[1] for r in rows),
        "chunks_total": n_chunks,
    }


async def chunks_by_id(session: AsyncSession, ids: list[str]) -> list[EvidenceItem]:
    """Look up evidence by id (M12 uses this to check that cited ids exist and what they say)."""
    if not ids:
        return []
    rows = await session.execute(
        select(Chunk, CardRow.name, CardRow.url)
        .join(CardRow, CardRow.id == Chunk.card_id)
        .where(Chunk.chunk_id.in_(ids))
    )
    now = datetime.now(UTC)
    return [
        EvidenceItem(
            evidence_id=c.chunk_id,
            card_id=c.card_id,
            card_name=name,
            quote=c.text[:QUOTE_CHARS],
            source=c.source,
            url=url,  # type: ignore[arg-type]
            published_at=c.published_at,
            retrieved_at=now,
        )
        for c, name, url in rows
    ]
