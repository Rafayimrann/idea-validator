"""Client for M5. Scouts fetch and scorers call the hosted model only through this."""

import json
from typing import Any

import httpx

from contracts import FetchRequest, FetchResponse, LLMMessage, LLMRequest, LLMResponse
from svc_common.http import post_model


class ToolsClient:
    def __init__(self, base_url: str, client: httpx.AsyncClient | None = None, caller: str = "unknown") -> None:
        self.base = base_url.rstrip("/")
        self.client = client or httpx.AsyncClient(timeout=180.0)
        self.caller = caller

    async def fetch(
        self,
        url: str,
        params: dict[str, str] | None = None,
        run_id: str | None = None,
        budget_pages: int | None = None,
        json_body: dict[str, object] | None = None,
    ) -> FetchResponse:
        req = FetchRequest(
            url=url,
            params=params or {},
            caller=self.caller,
            run_id=run_id,
            budget_pages=budget_pages,
            method="POST" if json_body is not None else "GET",
            json_body=json_body,
        )
        return await post_model(self.client, f"{self.base}/fetch", req, FetchResponse, "tools")

    async def fetch_json(
        self, url: str, params: dict[str, str] | None = None, json_body: dict[str, object] | None = None
    ) -> Any:
        return json.loads((await self.fetch(url, params, json_body=json_body)).text)

    async def llm(
        self,
        system: str,
        user: str,
        json_schema: dict[str, object] | None = None,
        max_tokens: int = 2000,
        *,
        run_id: str | None = None,
        budget_tokens: int | None = None,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        req = LLMRequest(
            system=system,
            messages=[LLMMessage(role="user", content=user)],
            json_schema=json_schema,
            max_tokens=max_tokens,
            caller=self.caller,
            run_id=run_id,
            budget_tokens=budget_tokens,
            model=model,
            temperature=temperature,
        )
        return await post_model(self.client, f"{self.base}/llm", req, LLMResponse, "tools")

    async def aclose(self) -> None:
        await self.client.aclose()
