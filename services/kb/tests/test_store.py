from datetime import UTC, date, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from contracts import IdeaCard, SearchFilters, SearchRequest
from ideadb.models import CardRow, Chunk, IngestionRun
from kb_svc import store
from kb_svc.embedder import HashEmbedder, OverlapReranker

pytestmark = pytest.mark.db
E = HashEmbedder()


def card(n: int, text: str, source: str = "hackernews", **kw: object) -> IdeaCard:
    base: dict[str, object] = dict(
        id=f"card_{n:08d}",
        name=f"Product {n}",
        summary=text[:60],
        source=source,
        url=f"https://example.org/{source}/{n}",
        published_at=date(2026, 1 + n % 12, 1),
        fetched_at=datetime(2026, 11, 1, tzinfo=UTC),
        text=text,
    )
    base.update(kw)
    return IdeaCard(**base)  # type: ignore[arg-type]


CARDS = [
    card(1, "budget tracker for university students who overspend on food"),
    card(2, "kubernetes cost dashboard for platform teams", source="github", niche_tags=["devtools"]),
    card(3, "flashcards app with spaced repetition for medical students", niche_tags=["education"]),
    card(4, "student budget planner that splits rent between roommates", source="github"),
]


async def count(db: AsyncSession, model: type) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def test_index_is_idempotent(db: AsyncSession) -> None:
    r1 = await store.index_cards(db, "test", CARDS, E)
    assert (r1.added, r1.skipped) == (4, 0)
    r2 = await store.index_cards(db, "test", CARDS, E)
    assert (r2.added, r2.updated, r2.skipped) == (0, 0, 4)
    assert await count(db, CardRow) == 4
    assert await count(db, Chunk) == r1.chunks
    assert await count(db, IngestionRun) == 2


async def test_changed_content_updates_and_keeps_id(db: AsyncSession) -> None:
    await store.index_cards(db, "test", CARDS[:1], E)
    changed = CARDS[0].model_copy(update={"id": "card_99999999", "text": "now also tracks textbooks"})
    r = await store.index_cards(db, "test", [changed], E)
    assert r.updated == 1
    rows = (await db.execute(select(CardRow))).scalars().all()
    assert [c.id for c in rows] == ["card_00000001"]


async def test_duplicate_urls_in_one_batch_are_skipped(db: AsyncSession) -> None:
    r = await store.index_cards(db, "test", [CARDS[0], CARDS[0]], E)
    assert (r.added, r.skipped) == (1, 1)


async def test_search_returns_evidence_with_ids(db: AsyncSession) -> None:
    await store.index_cards(db, "test", CARDS, E)
    items = await store.search(db, SearchRequest(query="student budget", k=3), E)
    assert items, "expected results"
    assert items[0].card_id in {"card_00000001", "card_00000004"}
    for it in items:
        assert it.evidence_id.startswith(it.card_id + "#c")
        assert it.score is not None


async def test_search_filters(db: AsyncSession) -> None:
    await store.index_cards(db, "test", CARDS, E)
    gh = await store.search(db, SearchRequest(query="student", filters=SearchFilters(sources=["github"])), E)
    assert {i.source for i in gh} == {"github"}
    edu = await store.search(db, SearchRequest(query="student", filters=SearchFilters(niches=["education"])), E)
    assert {i.card_id for i in edu} == {"card_00000003"}
    dated = await store.search(db, SearchRequest(query="student", filters=SearchFilters(date_from=date(2026, 4, 1))), E)
    assert all(i.published_at and i.published_at >= date(2026, 4, 1) for i in dated)


async def test_stats(db: AsyncSession) -> None:
    await store.index_cards(db, "test", CARDS, E)
    s = await store.stats(db)
    assert s["cards_total"] == 4
    assert s["cards_by_source"] == {"hackernews": 2, "github": 2}


def test_rrf_merge_rewards_agreement() -> None:
    fused = store.rrf_merge(["a", "b", "c"], ["c", "a", "d"])
    order = sorted(fused, key=lambda k: fused[k], reverse=True)
    assert order[:2] == ["a", "c"]  # in both lists near the top
    assert fused["a"] == pytest.approx(1 / 61 + 1 / 62)
    assert set(order) == {"a", "b", "c", "d"}


def test_or_query_is_safe_for_to_tsquery() -> None:
    assert store.or_query("Budget app: students' money!") == "budget | app | students | money"
    assert store.or_query("!!! ") == ""


async def test_keyword_mode_finds_exact_product_names(db: AsyncSession) -> None:
    named = card(9, "Zyntrix is a tool for planning study sessions", name="Zyntrix")
    await store.index_cards(db, "test", [*CARDS, named], E)
    items = await store.search(db, SearchRequest(query="Zyntrix", mode="keyword"), E)
    assert items and items[0].card_id == "card_00000009"
    assert items[0].score is not None  # cosine similarity is still reported


@pytest.mark.parametrize("mode", ["vector", "keyword", "hybrid", "hybrid_rerank"])
async def test_every_mode_returns_cited_evidence_and_respects_filters(db: AsyncSession, mode: str) -> None:
    await store.index_cards(db, "test", CARDS, E)
    req = SearchRequest(query="student budget planner", mode=mode, filters=SearchFilters(sources=["github"]))  # type: ignore[arg-type]
    items = await store.search(db, req, E, OverlapReranker())
    assert items
    assert {i.source for i in items} == {"github"}
    assert all(i.evidence_id.startswith(i.card_id + "#c") for i in items)
    assert all(i.rank_score is not None for i in items)


async def test_reranker_reorders_hybrid_results(db: AsyncSession) -> None:
    await store.index_cards(db, "test", CARDS, E)
    items = await store.search(db, SearchRequest(query="roommates rent", mode="hybrid_rerank"), E, OverlapReranker())
    assert items[0].card_id == "card_00000004"  # the only card mentioning roommates and rent


async def test_chunks_by_id_returns_only_existing(db: AsyncSession) -> None:
    await store.index_cards(db, "test", CARDS, E)
    got = await store.chunks_by_id(db, ["card_00000001#c0", "card_deadbeef#c0"])
    assert [g.evidence_id for g in got] == ["card_00000001#c0"]
    assert await store.chunks_by_id(db, []) == []
