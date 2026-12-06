import json
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from analyst_svc import main as api
from analyst_svc.build import build
from contracts import IdeaCard
from ideadb.models import CardNiche, GapRow, NicheRow, NicheStat
from ideadb.session import session_factory
from kb_svc.embedder import HashEmbedder
from kb_svc.store import index_cards

pytestmark = pytest.mark.db
E = HashEmbedder()
TOPICS = {
    "finance": "budget expense money rent savings bank invoice tracker",
    "music": "piano midi keyboard chords melody audio synth drum",
    "devops": "kubernetes cluster deploy container docker helm pods",
}


def cards() -> list[IdeaCard]:
    out = []
    n = 0
    for topic, words in TOPICS.items():
        for i in range(24):
            n += 1
            ask = topic == "finance" and i % 3 == 0  # finance has many questions, few products
            month = 1 + (i % 12)
            out.append(
                IdeaCard(
                    id=f"card_{n:08d}",
                    name=f"{topic} {i}",
                    summary=words,
                    source="hackernews" if i % 2 else "github",
                    url=f"https://example.org/{topic}/{i}",  # type: ignore[arg-type]
                    published_at=date(2026, month, 3),
                    fetched_at=datetime(2026, 12, 1, tzinfo=UTC),
                    stage="discussion" if ask else "launched",
                    text=f"{words} {words.split()[i % len(words.split())]}",
                )
            )
    return out


@pytest.fixture
async def built(db: AsyncSession) -> AsyncIterator[str]:
    await index_cards(db, "test", cards(), E)
    r = await build(session_factory(), tools=None, today=date(2026, 12, 15))
    yield r.build_id


async def test_build_creates_niches_stats_links_and_gaps(built: str, db: AsyncSession) -> None:
    niches = list((await db.execute(select(NicheRow))).scalars())
    assert len(niches) >= 3
    assert sum(n.size for n in niches) <= 72
    assert all(n.status in {"rising", "flat", "saturated"} for n in niches)
    assert (await db.execute(select(func.count()).select_from(CardNiche))).scalar_one() >= 60
    stats = (await db.execute(select(func.count()).select_from(NicheStat))).scalar_one()
    assert stats == len(niches) * 18
    gaps = list((await db.execute(select(GapRow))).scalars())
    assert gaps, "finance has 8 questions and few products: expected a gap"
    assert all(g.evidence_ids and g.evidence_ids[0].endswith("#c0") for g in gaps)


async def test_rebuild_replaces_the_previous_map(built: str, db: AsyncSession) -> None:
    first = (await db.execute(select(func.count()).select_from(NicheRow))).scalar_one()
    await build(session_factory(), tools=None, today=date(2026, 12, 15))
    assert (await db.execute(select(func.count()).select_from(NicheRow))).scalar_one() == first


async def test_api_lists_niches_gaps_and_matches_text(built: str) -> None:
    def fake_kb(request: httpx.Request) -> httpx.Response:
        texts = json.loads(request.content)["texts"]
        return httpx.Response(200, json={"vectors": [E.embed_query(t) for t in texts], "embed_model": E.name})

    api.state.http = httpx.AsyncClient(transport=httpx.MockTransport(fake_kb))
    api.state.kb_url = "http://kb"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://t") as c:
        niches = (await c.get("/niches")).json()
        assert niches and niches[0]["size"] >= niches[-1]["size"]
        one = (await c.get(f"/niches/{niches[0]['id']}")).json()
        assert len(one["months"]) == 18 and one["example_cards"]
        assert (await c.get("/niches/nope")).status_code == 404
        gaps = (await c.get("/gaps")).json()
        assert gaps[0]["score"] >= gaps[-1]["score"]
        m = (await c.post("/match", json={"text": "piano midi keyboard app", "k": 2})).json()
        assert len(m["matches"]) == 2
        top = m["matches"][0]["niche"]
        assert any(
            k in top["keywords"] for k in ("piano", "midi", "keyboard", "chords", "melody", "audio", "synth", "drum")
        )
