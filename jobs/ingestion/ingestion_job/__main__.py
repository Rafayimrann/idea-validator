"""M6i ingestion job: read scout output (JSONL of IdeaCards), validate, dedupe, and send to M6 /index
in batches. M6 chunks, embeds and stores. Safe to re-run: M6 skips URLs it already has unchanged.

    python -m ingestion_job --input /data/raw --kb-url http://kb:8000
    python -m ingestion_job --input data/snapshot            # seed from the committed snapshot
"""

import argparse
import asyncio
import logging
import os
import sys
from collections import defaultdict
from pathlib import Path

import httpx
from pydantic import ValidationError

from contracts import IdeaCard, IndexRequest, IndexResponse
from svc_common.app import setup_logging
from svc_common.http import post_model

log = logging.getLogger("ingestion")
BATCH = 50


def load_cards(paths: list[Path]) -> tuple[dict[str, list[IdeaCard]], int]:
    """Read every *.jsonl, keep the first card per URL. Returns cards grouped by source and the
    number of lines dropped (invalid or duplicate)."""
    by_source: dict[str, list[IdeaCard]] = defaultdict(list)
    seen: set[str] = set()
    dropped = 0
    for path in paths:
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if not line.strip():
                continue
            try:
                card = IdeaCard.model_validate_json(line)
            except ValidationError as e:
                log.warning("%s:%d invalid card dropped: %s", path, n, e.errors()[0]["msg"])
                dropped += 1
                continue
            if str(card.url) in seen:
                dropped += 1
                continue
            seen.add(str(card.url))
            by_source[card.source].append(card)
    return dict(by_source), dropped


def find_files(inp: Path) -> list[Path]:
    return sorted(inp.glob("*.jsonl")) if inp.is_dir() else [inp]


async def ingest(inp: Path, kb_url: str) -> dict[str, IndexResponse]:
    files = find_files(inp)
    if not files:
        raise SystemExit(f"no .jsonl files in {inp}")
    by_source, dropped = load_cards(files)
    log.info("loaded %d cards from %d files (%d dropped)", sum(map(len, by_source.values())), len(files), dropped)
    totals: dict[str, IndexResponse] = {}
    async with httpx.AsyncClient(timeout=600.0) as client:
        for source, cards in by_source.items():
            total = IndexResponse(added=0, updated=0, skipped=0, chunks=0)
            for i in range(0, len(cards), BATCH):
                r = await post_model(
                    client,
                    f"{kb_url}/index",
                    IndexRequest(source=source, cards=cards[i : i + BATCH]),
                    IndexResponse,
                    "kb",
                )
                total = IndexResponse(
                    added=total.added + r.added,
                    updated=total.updated + r.updated,
                    skipped=total.skipped + r.skipped,
                    chunks=total.chunks + r.chunks,
                )
            log.info("source=%s %s", source, total.model_dump())
            totals[source] = total
    return totals


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, required=True, help="a .jsonl file or a folder of them")
    p.add_argument("--kb-url", default=os.environ.get("KB_URL", "http://localhost:8004"))
    a = p.parse_args()
    asyncio.run(ingest(a.input, a.kb_url.rstrip("/")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
