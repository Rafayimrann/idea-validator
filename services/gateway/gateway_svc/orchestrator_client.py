"""Gateway -> M3 (runs and student actions) and -> M12 (input rail)."""

import logging
import os
from typing import Any

import httpx

from gateway_svc.errors import ConflictError, DomainError

log = logging.getLogger("gateway")


class UpstreamError(DomainError):
    status = 503


class OrchestratorClient:
    def __init__(self, client: httpx.AsyncClient, base_url: str | None = None, critic_url: str | None = None) -> None:
        self.client = client
        self.base = (base_url or os.environ.get("ORCHESTRATOR_URL", "http://orchestrator:8000")).rstrip("/")
        self.critic = (critic_url or os.environ.get("CRITIC_URL", "http://critic:8000")).rstrip("/")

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

    async def _post(self, path: str, body: dict[str, Any], wait_s: float = 30.0) -> dict[str, Any]:
        try:
            r = await self.client.post(f"{self.base}{path}", json=body, timeout=wait_s)
        except httpx.HTTPError as e:
            raise UpstreamError(f"orchestrator unavailable: {e}") from e
        if r.status_code == 409:
            raise ConflictError(r.json().get("detail", "conflict"))
        if r.status_code >= 400:
            raise UpstreamError(f"orchestrator answered {r.status_code}")
        data: dict[str, Any] = r.json()
        return data

    async def answer(self, run_id: str, answers: list[dict[str, str]]) -> dict[str, Any]:
        return await self._post(f"/runs/{run_id}/answer", {"answers": answers})

    async def approve(self, run_id: str, approve: bool) -> dict[str, Any]:
        return await self._post(f"/runs/{run_id}/approve", {"approve": approve})

    async def challenge(self, run_id: str, dimension: str) -> dict[str, Any]:
        return await self._post(f"/runs/{run_id}/challenge", {"dimension": dimension}, wait_s=90.0)

    async def trace(self, run_id: str) -> list[dict[str, Any]]:
        try:
            r = await self.client.get(f"{self.base}/runs/{run_id}/trace", timeout=10.0)
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise UpstreamError(f"orchestrator unavailable: {e}") from e
        data: list[dict[str, Any]] = r.json()
        return data

    async def rail(self, text: str) -> tuple[bool, list[str]]:
        """M12 input rail. If the critic is down the text is still checked locally (fail safe)."""
        try:
            r = await self.client.post(f"{self.critic}/rail", json={"text": text}, timeout=5.0)
            r.raise_for_status()
            data = r.json()
            return bool(data["allowed"]), list(data.get("reasons", []))
        except httpx.HTTPError:
            from svc_common.guardrails import injection_findings

            found = injection_findings(text)
            return (not found), [f"instruction-like text: '{f}'" for f in found[:3]]
