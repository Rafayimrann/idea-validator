"""Hosted-model connector (M5 /llm). Scorers never call the model API themselves: the
NetworkPolicy lets only M5 reach the internet, so every model call comes through here.

Uses the Anthropic SDK. `json_schema` requests use structured outputs (output_config.format), so
the reply is valid JSON for that schema; the scorer still validates it against the contract.
"""

import json
import logging
import time
from typing import Protocol

import anthropic
from anthropic.types.beta import BetaMessageParam, BetaOutputConfigParam

from contracts import LLMRequest, LLMResponse
from tools_svc.settings import Settings

log = logging.getLogger("tools.llm")

# USD per million tokens (input, output). Used for traces and budgets.
PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


class LLMUnavailableError(Exception):
    pass


class LLMRefusedError(Exception):
    pass


class LLMClient(Protocol):
    async def complete(self, req: LLMRequest) -> LLMResponse: ...


def cost_usd(model: str, tokens_in: int, tokens_out: int) -> float:
    p_in, p_out = PRICES.get(model, (0.0, 0.0))
    return round(tokens_in * p_in / 1e6 + tokens_out * p_out / 1e6, 6)


class AnthropicClient:
    def __init__(self, settings: Settings) -> None:
        if not settings.anthropic_api_key:
            raise LLMUnavailableError("ANTHROPIC_API_KEY is not set")
        self.model = settings.llm_model
        self.effort = settings.llm_effort
        self.client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, max_retries=2, timeout=120.0)

    async def complete(self, req: LLMRequest) -> LLMResponse:
        output_config: BetaOutputConfigParam = {"effort": self.effort}  # type: ignore[typeddict-item]
        if req.json_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": req.json_schema}
        messages: list[BetaMessageParam] = []
        for m in req.messages:
            if m.role == "user":
                messages.append({"role": "user", "content": m.content})
            else:
                messages.append({"role": "assistant", "content": m.content})
        start = time.perf_counter()
        try:
            resp = await self.client.beta.messages.create(
                model=self.model,
                max_tokens=req.max_tokens,
                system=req.system,
                messages=messages,
                output_config=output_config,
                # On a policy refusal the API retries on a fallback model inside the same call.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.RateLimitError as e:
            raise LLMUnavailableError(f"rate limited: {e}") from e
        except anthropic.APIConnectionError as e:
            raise LLMUnavailableError(f"cannot reach the model API: {e}") from e
        except anthropic.APIStatusError as e:
            raise LLMUnavailableError(f"model API error {e.status_code}: {e.message}") from e
        latency_ms = int((time.perf_counter() - start) * 1000)
        if resp.stop_reason == "refusal":
            raise LLMRefusedError("the model declined this request")
        text = "".join(b.text for b in resp.content if b.type == "text")
        model = resp.model
        tin, tout = resp.usage.input_tokens, resp.usage.output_tokens
        return LLMResponse(
            text=text,
            model=model,
            tokens_in=tin,
            tokens_out=tout,
            cost_usd=cost_usd(model, tin, tout),
            latency_ms=latency_ms,
            stop_reason=resp.stop_reason,
        )


class ScriptedClient:
    """Returns recorded replies in order. Used by tests and the offline demo (LLM_PROVIDER=scripted)."""

    def __init__(self, replies: list[str] | None = None) -> None:
        self.replies = list(replies or [])
        self.requests: list[LLMRequest] = []

    async def complete(self, req: LLMRequest) -> LLMResponse:
        self.requests.append(req)
        text = self.replies.pop(0) if self.replies else json.dumps({"error": "no scripted reply"})
        return LLMResponse(text=text, model="scripted", tokens_in=0, tokens_out=0, cost_usd=0.0, latency_ms=0)


def make_client(settings: Settings) -> LLMClient | None:
    if settings.llm_provider == "anthropic":
        try:
            return AnthropicClient(settings)
        except LLMUnavailableError as e:
            log.warning("LLM disabled: %s", e)
            return None
    if settings.llm_provider == "scripted":
        return ScriptedClient()
    log.warning("unknown LLM_PROVIDER %r; LLM disabled", settings.llm_provider)
    return None
