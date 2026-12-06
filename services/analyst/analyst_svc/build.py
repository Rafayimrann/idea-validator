"""Rebuild the niche map from the knowledge base (run after each ingestion, as a CronJob):

    python -m analyst_svc.build                 # names niches with the model when TOOLS_URL is set
    python -m analyst_svc.build --no-llm        # keyword names only

Steps: card vectors (mean of chunk embeddings) -> k-means clusters (docs/decisions/0008) -> TF-IDF keywords -> names ->
monthly launches and mentions -> share-of-launches slope -> rising / flat / saturated -> gaps.
A build replaces the previous niche map in one transaction.
"""

import argparse
import logging
import os
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

import numpy as np
from pgvector.sqlalchemy import Vector
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from analyst_svc import trends
from analyst_svc.clustering import centroid, cluster, top_keywords
from analyst_svc.naming import LLM, name_niche
from ideadb.models import EMBED_DIM, AnalystBuild, CardNiche, CardRow, Chunk, GapRow, NicheRow, NicheStat
from ideadb.session import dispose, session_factory
from svc_common.aio import run as aio_run
from svc_common.app import setup_logging

log = logging.getLogger("analyst.build")
MONTHS = 18
DEMAND_STAGES = {"discussion"}  # Ask HN etc.: people describing a problem


@dataclass
class CardInfo:
    id: str
    name: str
    text: str
    stage: str
    published_at: date | None
    vector: list[float]


@dataclass
class NicheCalc:
    cluster: int
    idx: list[int]
    supply: list[CardInfo]
    demand: list[CardInfo]
    launches: list[int]
    mentions: list[int]
    share: list[float]
    slope: float


@dataclass
class BuildResult:
    build_id: str
    n_cards: int
    n_niches: int
    noise: int
    niche_ids: list[str] = field(default_factory=list)


async def load_cards(s: AsyncSession) -> list[CardInfo]:
    rows = await s.execute(
        select(
            CardRow.id,
            CardRow.name,
            CardRow.summary,
            CardRow.stage,
            CardRow.published_at,
            func.avg(Chunk.embedding, type_=Vector(EMBED_DIM)).label("vec"),
        )
        .join(Chunk, Chunk.card_id == CardRow.id)
        .group_by(CardRow.id)
    )
    return [
        CardInfo(id=r[0], name=r[1], text=f"{r[1]}. {r[2]}", stage=r[3], published_at=r[4], vector=list(r[5]))
        for r in rows
    ]


async def build(factory: async_sessionmaker[AsyncSession], tools: LLM | None, today: date | None = None) -> BuildResult:
    today = today or datetime.now(UTC).date()
    async with factory() as s:
        cards = await load_cards(s)
    if not cards:
        raise SystemExit("knowledge base is empty: run ingestion first")
    vectors = np.array([c.vector for c in cards], dtype=np.float64)
    labels = cluster(vectors)
    cluster_ids = sorted(c for c in set(labels.tolist()) if c >= 0)
    members: dict[int, list[int]] = defaultdict(list)
    for i, lab in enumerate(labels.tolist()):
        if lab >= 0:
            members[lab].append(i)
    keywords = top_keywords({c: [cards[i].text for i in members[c]] for c in cluster_ids})

    months = trends.last_months(today, MONTHS)
    all_launches = trends.monthly_counts((c.published_at for c in cards if c.stage not in DEMAND_STAGES), months)

    niches: list[NicheCalc] = []
    for c in cluster_ids:
        idx = members[c]
        supply_cards = [cards[i] for i in idx if cards[i].stage not in DEMAND_STAGES]
        demand_cards = [cards[i] for i in idx if cards[i].stage in DEMAND_STAGES]
        launches = trends.monthly_counts((x.published_at for x in supply_cards), months)
        mentions = trends.monthly_counts((x.published_at for x in demand_cards), months)
        share = trends.shares(launches, all_launches)
        niches.append(
            NicheCalc(
                cluster=c,
                idx=idx,
                supply=supply_cards,
                demand=demand_cards,
                launches=launches,
                mentions=mentions,
                share=share,
                slope=trends.relative_slope(share[-trends.SLOPE_MONTHS :]),
            )
        )
    supply_threshold = trends.percentile([len(n.supply) for n in niches], trends.SATURATED_SUPPLY_PCTL)

    async with factory() as s, s.begin():
        b = AnalystBuild(
            n_cards=len(cards),
            noise=int((labels == -1).sum()),
            params={"months": MONTHS, "method": os.environ.get("CLUSTER_METHOD", "kmeans")},
        )
        s.add(b)
        await s.flush()
        await s.execute(delete(NicheRow))  # cascades to stats, card links and gaps
        result = BuildResult(build_id=b.id, n_cards=len(cards), n_niches=len(niches), noise=b.noise)
        for n in niches:
            kws = keywords.get(n.cluster, [])
            name, desc, source = await name_niche(tools, kws, [cards[i].name for i in n.idx[:10]])
            niche_id = f"niche_{b.id[3:11]}_{n.cluster:03d}"
            s.add(
                NicheRow(
                    id=niche_id,
                    build_id=b.id,
                    name=name,
                    description=desc,
                    keywords=kws,
                    size=len(n.idx),
                    supply=len(n.supply),
                    demand=len(n.demand),
                    trend_slope=n.slope,
                    status=trends.classify(n.slope, len(n.supply), supply_threshold),
                    label_source=source,
                    centroid=centroid(vectors[n.idx]),
                )
            )
            await s.flush()
            for m, launches_m, mentions_m, share_m in zip(months, n.launches, n.mentions, n.share, strict=True):
                s.add(NicheStat(niche_id=niche_id, month=m, launches=launches_m, mentions=mentions_m, share=share_m))
            for i in n.idx:
                s.add(CardNiche(card_id=cards[i].id, niche_id=niche_id))
            gscore = trends.gap_score(len(n.demand), len(n.supply), n.slope)
            if gscore > 0:
                asks = sorted(n.demand, key=lambda x: x.published_at or date.min, reverse=True)[:5]
                s.add(
                    GapRow(
                        niche_id=niche_id,
                        title=f"Unmet need in {name}",
                        description="People ask: " + " | ".join(a.name for a in asks[:3]),
                        evidence_ids=[f"{a.id}#c0" for a in asks],
                        demand=len(n.demand),
                        supply=len(n.supply),
                        score=gscore,
                    )
                )
            result.niche_ids.append(niche_id)
        b.n_niches = len(niches)
        b.finished_at = datetime.now(UTC)
    log.info("build %s: %d cards, %d niches, %d noise", b.id, len(cards), len(niches), result.noise)
    return result


async def _main(use_llm: bool) -> None:
    tools = None
    if use_llm and os.environ.get("TOOLS_URL"):
        from svc_common.tools_client import ToolsClient

        tools = ToolsClient(os.environ["TOOLS_URL"], caller="analyst")
    try:
        await build(session_factory(), tools)
    finally:
        if tools is not None:
            await tools.aclose()
        await dispose()


def main() -> None:
    setup_logging()
    p = argparse.ArgumentParser()
    p.add_argument("--no-llm", action="store_true")
    a = p.parse_args()
    aio_run(_main(not a.no_llm))


if __name__ == "__main__":
    main()
