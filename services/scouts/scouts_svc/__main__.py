"""Scout CLI (runs as a k8s CronJob init container, or by hand):

    python -m scouts_svc --source hackernews --limit 200 --out /data/raw/hackernews.jsonl

Writes one IdeaCard JSON per line. The ingestion job (M6i) reads these files.
"""

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from scouts_svc.sources import SOURCES
from svc_common.app import setup_logging
from svc_common.tools_client import ToolsClient

log = logging.getLogger("scouts")


async def run(source: str, limit: int, out: Path, tools_url: str) -> int:
    tools = ToolsClient(tools_url, caller=f"scout:{source}")
    try:
        cards = await SOURCES[source](tools, limit)
    finally:
        await tools.aclose()
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as f:
        for c in cards:
            f.write(c.model_dump_json() + "\n")
    log.info("source=%s wrote %d cards to %s", source, len(cards), out)
    return len(cards)


def main() -> int:
    setup_logging()
    p = argparse.ArgumentParser()
    p.add_argument("--source", choices=sorted(SOURCES), required=True)
    p.add_argument("--limit", type=int, default=200)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--tools-url", default=os.environ.get("TOOLS_URL", "http://localhost:8005"))
    p.add_argument("--allow-empty", action="store_true", help="exit 0 even with no cards (optional sources)")
    a = p.parse_args()
    n = asyncio.run(run(a.source, a.limit, a.out, a.tools_url))
    return 0 if n > 0 or a.allow_empty else 1


if __name__ == "__main__":
    sys.exit(main())
