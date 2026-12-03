import logging
import os

import httpx

log = logging.getLogger("gateway")


class OrchestratorClient:
    def __init__(self, client: httpx.AsyncClient, base_url: str | None = None) -> None:
        self.client = client
        self.base = (base_url or os.environ.get("ORCHESTRATOR_URL", "http://orchestrator:8000")).rstrip("/")

    async def start(self, run_id: str) -> bool:
        try:
            r = await self.client.post(f"{self.base}/runs", json={"run_id": run_id}, timeout=10.0)
            r.raise_for_status()
            return True
        except httpx.HTTPError:
            log.exception(
                "could not hand run %s to the orchestrator; it stays QUEUED and is resumed on restart", run_id
            )
            return False
