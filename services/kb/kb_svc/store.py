"""M6 storage: idempotent indexing and vector search over pgvector.

Indexing is keyed by URL. Same URL + same content hash -> skipped; same URL + new content ->
updated and re-chunked. Re-running ingestion therefore never adds duplicates.
"""

from datetime import UTC, datetime

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from contracts import EvidenceItem, IdeaCard, IndexResponse, SearchRequest
from ideadb.models import CardRow, CardSource, Chunk, IngestionRun
from kb_svc.chunking import chunk_card, content_hash
from kb_svc.embedder import Embedder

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
        vectors = embedder.embed_passages([t for _, _, t in pieces])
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


async def search(session: AsyncSession, req: SearchRequest, embedder: Embedder) -> list[EvidenceItem]:
    """Vector-only search (Phase 1). Phase 2 adds keyword search, RRF and a reranker."""
    qvec = embedder.embed_query(req.query)
    distance = Chunk.embedding.cosine_distance(qvec)
    stmt = (
        select(Chunk, CardRow.name, CardRow.url, (1 - distance).label("sim"))
        .join(CardRow, CardRow.id == Chunk.card_id)
        .where(Chunk.embed_model == embedder.name)
    )
    f = req.filters
    if f.sources:
        stmt = stmt.where(Chunk.source.in_(f.sources))
    if f.date_from:
        stmt = stmt.where(Chunk.published_at >= f.date_from)
    if f.date_to:
        stmt = stmt.where(Chunk.published_at <= f.date_to)
    if f.niches:
        stmt = stmt.where(CardRow.niche_tags.op("?|")(text(":niches").bindparams(niches=f.niches)))
    stmt = stmt.order_by(distance).limit(req.k * 4)

    now = datetime.now(UTC)
    per_card: dict[str, int] = {}
    items: list[EvidenceItem] = []
    for chunk, name, url, sim in (await session.execute(stmt)).all():
        if per_card.get(chunk.card_id, 0) >= MAX_CHUNKS_PER_CARD:
            continue
        per_card[chunk.card_id] = per_card.get(chunk.card_id, 0) + 1
        items.append(
            EvidenceItem(
                evidence_id=chunk.chunk_id,
                card_id=chunk.card_id,
                card_name=name,
                quote=chunk.text[:QUOTE_CHARS],
                source=chunk.source,
                url=url,
                published_at=chunk.published_at,
                retrieved_at=now,
                score=round(float(sim), 4),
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
