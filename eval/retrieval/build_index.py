"""Build the knowledge-base index straight from data/snapshot (no running services). Used by the CI
retrieval gate and handy locally:  DATABASE_URL=... python eval/retrieval/build_index.py"""

import sys
from pathlib import Path

from ideadb.migrate import main as migrate
from ideadb.session import dispose, session_factory
from ingestion_job.__main__ import find_files, load_cards
from kb_svc.embedder import make_embedder
from kb_svc.store import index_cards
from svc_common.aio import run as aio_run

SNAPSHOT = Path(__file__).resolve().parents[2] / "data" / "snapshot"


async def build(snapshot: Path) -> None:
    by_source, dropped = load_cards(find_files(snapshot))
    embedder = make_embedder()
    for source, cards in by_source.items():
        for i in range(0, len(cards), 100):
            async with session_factory()() as s:
                r = await index_cards(s, source, cards[i : i + 100], embedder)
            print(f"{source}: +{r.added} (skipped {r.skipped})", flush=True)
    await dispose()
    print(f"done ({dropped} dropped)")


if __name__ == "__main__":
    migrate(["migrate", "head"])
    aio_run(build(Path(sys.argv[1]) if len(sys.argv) > 1 else SNAPSHOT))
