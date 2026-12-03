from datetime import UTC, datetime

import pytest

from contracts import IdeaCard
from kb_svc.chunking import chunk_card, chunk_text, content_hash
from kb_svc.embedder import HashEmbedder


def card(**kw: object) -> IdeaCard:
    base: dict[str, object] = dict(
        id="card_abc12345",
        name="Budgetly",
        summary="Budgeting for students",
        source="hackernews",
        url="https://news.ycombinator.com/item?id=1",
        fetched_at=datetime(2026, 11, 1, tzinfo=UTC),
        text="Students lose track of spending.",
    )
    base.update(kw)
    return IdeaCard(**base)  # type: ignore[arg-type]


def test_short_text_is_one_chunk() -> None:
    assert chunk_text("a b c") == ["a b c"]
    assert chunk_text("") == []


def test_chunks_overlap_and_cover_everything() -> None:
    words = [f"w{i}" for i in range(250)]
    chunks = chunk_text(" ".join(words), max_words=100, overlap=20)
    assert len(chunks) == 3
    assert chunks[0].split()[-20:] == chunks[1].split()[:20]
    assert chunks[-1].split()[-1] == "w249"


def test_bad_overlap() -> None:
    with pytest.raises(ValueError):
        chunk_text("x", max_words=10, overlap=10)


def test_chunk_ids_keep_card_id() -> None:
    ids = [cid for cid, _, _ in chunk_card(card(text="word " * 300))]
    assert ids[0] == "card_abc12345#c0"
    assert all(i.startswith("card_abc12345#c") for i in ids)
    assert len(ids) == len(set(ids))


def test_content_hash_changes_with_text() -> None:
    assert content_hash(card()) == content_hash(card())
    assert content_hash(card()) != content_hash(card(text="different"))


def test_hash_embedder_is_normalised_and_deterministic() -> None:
    e = HashEmbedder()
    v1 = e.embed_query("student budget app")
    assert v1 == e.embed_query("student budget app")
    assert abs(sum(x * x for x in v1) - 1) < 1e-9
    assert len(v1) == 384
