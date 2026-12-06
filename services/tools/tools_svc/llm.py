"""Hosted-model connector (M5 /llm). Scorers and agents never call the model API themselves: the
NetworkPolicy lets only M5 reach the internet, so every model call comes through here.

Provider: Groq's OpenAI-compatible Chat Completions API (default model openai/gpt-oss-120b).
Each call passes: per-run token budget -> response cache -> request and token-per-minute limits
(free-tier friendly) -> request with back-off on 429/5xx.

JSON: when a schema is given, the request uses JSON mode (`response_format: json_object`) and the
schema is added to the system prompt. JSON mode guarantees valid JSON, not the schema, so callers
still validate the reply against the contract (and retry or fall back).
"""

import hashlib
import json
import logging
import time
from typing import Any, Protocol

import httpx
from prometheus_client import Counter, Histogram

from contracts import LLMRequest, LLMResponse
from tools_svc.ratelimit import TokenBucket
from tools_svc.settings import Settings
from tools_svc.store import KV

log = logging.getLogger("tools.llm")

LLM_CALLS = Counter("llm_calls_total", "Model calls", ["model", "caller", "outcome"])
LLM_TOKENS = Counter("llm_tokens_total", "Model tokens", ["model", "direction"])
LLM_LATENCY = Histogram("llm_latency_seconds", "Model call latency", ["model"])


class LLMUnavailableError(Exception):
    pass


class LLMRefusedError(Exception):
    pass


class LLMBudgetError(Exception):
    pass


class LLMClient(Protocol):
    provider: str

    async def complete(self, req: LLMRequest) -> LLMResponse: ...


def estimate_tokens(req: LLMRequest) -> int:
    """Rough count (4 characters per token) used for rate limiting before the real count is known."""
    chars = len(req.system) + sum(len(m.content) for m in req.messages)
    return chars // 4 + req.max_tokens


def cache_key(req: LLMRequest, model: str) -> str:
    payload = json.dumps(
        {
            "m": model,
            "s": req.system,
            "msg": [m.model_dump() for m in req.messages],
            "schema": req.json_schema,
            "t": req.temperature,
            "max": req.max_tokens,
        },
        sort_keys=True,
    )
    return "llm:" + hashlib.sha256(payload.encode()).hexdigest()


class GroqClient:
    """Groq Chat Completions (OpenAI-compatible) over plain HTTPS."""

    provider = "groq"

    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        if not settings.groq_api_key:
            raise LLMUnavailableError("GROQ_API_KEY is not set")
        self.s = settings
        self.client = client or httpx.AsyncClient(timeout=120.0)
        self.requests = TokenBucket(settings.llm_rpm / 60.0, max(1.0, settings.llm_rpm / 6))
        self.tokens = TokenBucket(settings.llm_tpm / 60.0, float(settings.llm_tpm))
        self.sleep_s = 0.0

    def body(self, req: LLMRequest, model: str) -> dict[str, Any]:
        system = req.system
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": req.max_tokens,
            "temperature": req.temperature,
        }
        if self.s.llm_reasoning_effort:
            body["reasoning_effort"] = self.s.llm_reasoning_effort
        if req.json_schema is not None:
            system += (
                "\n\nReply with a single JSON object that matches this JSON Schema exactly, and nothing else:\n"
                + json.dumps(req.json_schema)
            )
            body["response_format"] = {"type": "json_object"}
        body["messages"] = [{"role": "system", "content": system}] + [
            {"role": m.role, "content": m.content} for m in req.messages
        ]
        return body

    async def complete(self, req: LLMRequest) -> LLMResponse:
        model = req.model or self.s.llm_model
        await self.requests.take()
        await self.tokens.take(estimate_tokens(req))
        headers = {"Authorization": f"Bearer {self.s.groq_api_key}", "Content-Type": "application/json"}
        url = f"{self.s.llm_base_url.rstrip('/')}/chat/completions"
        start = time.perf_counter()
        resp: httpx.Response | None = None
        for attempt in range(4):
            try:
                resp = await self.client.post(url, json=self.body(req, model), headers=headers)
            except httpx.HTTPError as e:
                if attempt == 3:
                    raise LLMUnavailableError(f"cannot reach the model API: {e}") from e
                await _sleep(2**attempt)
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                retry_after = resp.headers.get("retry-after", "")
                try:
                    delay = float(retry_after)
                except ValueError:
                    delay = 2.0**attempt
                if attempt < 3 and delay <= 60:
                    log.warning("model API %s; retrying in %.1fs", resp.status_code, delay)
                    await _sleep(delay)
                    continue
                raise LLMUnavailableError(f"model API {resp.status_code}: rate limit or outage ({resp.text[:200]})")
            break
        assert resp is not None
        if resp.status_code >= 400:
            raise LLMUnavailableError(f"model API error {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        choice = data["choices"][0]
        text = choice["message"].get("content") or ""
        usage = data.get("usage", {})
        tin, tout = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        cost = round(tin * self.s.llm_price_in / 1e6 + tout * self.s.llm_price_out / 1e6, 6)
        return LLMResponse(
            text=text,
            model=data.get("model", model),
            tokens_in=tin,
            tokens_out=tout,
            cost_usd=cost,
            latency_ms=int((time.perf_counter() - start) * 1000),
            stop_reason=choice.get("finish_reason"),
            provider=self.provider,
        )


async def _sleep(s: float) -> None:
    import asyncio

    await asyncio.sleep(s)


class ScriptedClient:
    """Returns recorded replies in order. Used by tests and offline demos (LLM_PROVIDER=scripted)."""

    provider = "scripted"

    def __init__(self, replies: list[str] | None = None) -> None:
        self.replies = list(replies or [])
        self.requests: list[LLMRequest] = []

    async def complete(self, req: LLMRequest) -> LLMResponse:
        self.requests.append(req)
        text = self.replies.pop(0) if self.replies else json.dumps({"error": "no scripted reply"})
        return LLMResponse(
            text=text, model="scripted", tokens_in=10, tokens_out=5, cost_usd=0.0, latency_ms=0, provider="scripted"
        )


class LLMService:
    """Budget + cache + metrics around a provider client."""

    def __init__(self, client: LLMClient, kv: KV, settings: Settings) -> None:
        self.client = client
        self.kv = kv
        self.s = settings

    async def complete(self, req: LLMRequest) -> LLMResponse:
        model = req.model or self.s.llm_model
        if req.run_id and req.budget_tokens is not None:
            used = int(await self.kv.get(f"budget:tokens:{req.run_id}") or 0)
            if used + estimate_tokens(req) > req.budget_tokens:
                LLM_CALLS.labels(model, req.caller, "over_budget").inc()
                raise LLMBudgetError(f"run {req.run_id} would exceed its token budget ({req.budget_tokens})")
        key = cache_key(req, model)
        cached = await self.kv.get(key)
        if cached is not None:
            LLM_CALLS.labels(model, req.caller, "cache_hit").inc()
            return LLMResponse.model_validate_json(cached).model_copy(update={"cache_hit": True, "latency_ms": 0})
        try:
            resp = await self.client.complete(req)
        except LLMUnavailableError:
            LLM_CALLS.labels(model, req.caller, "error").inc()
            raise
        LLM_CALLS.labels(resp.model, req.caller, "ok").inc()
        LLM_TOKENS.labels(resp.model, "in").inc(resp.tokens_in)
        LLM_TOKENS.labels(resp.model, "out").inc(resp.tokens_out)
        LLM_LATENCY.labels(resp.model).observe(resp.latency_ms / 1000)
        if req.run_id:
            await self.kv.incr(f"budget:tokens:{req.run_id}", resp.tokens_in + resp.tokens_out, 86400)
        if resp.stop_reason not in ("length",):  # never cache a cut-off reply
            await self.kv.set(key, resp.model_dump_json(), self.s.llm_cache_ttl_s)
        return resp


def make_client(settings: Settings) -> LLMClient | None:
    if settings.llm_provider == "groq":
        try:
            return GroqClient(settings)
        except LLMUnavailableError as e:
            log.warning("LLM disabled: %s", e)
            return None
    if settings.llm_provider == "scripted":
        return ScriptedClient()
    log.warning("unknown LLM_PROVIDER %r; LLM disabled", settings.llm_provider)
    return None
