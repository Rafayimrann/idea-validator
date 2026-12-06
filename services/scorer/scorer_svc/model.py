"""Talk to the fine-tuned model and check its reply.

The GGUF model runs in a llama.cpp server (the official image, run as a sidecar container in
Kubernetes and as its own service in Compose). It serves an OpenAI-compatible
/v1/chat/completions; this module only sends the prompt and checks the JSON that comes back.
"""

import json
import re
from dataclasses import dataclass

import httpx

REPLY_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "score": {"type": "number", "minimum": 0, "maximum": 5},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "evidence_ids": {"type": "array", "items": {"type": "string"}},
        "reason": {"type": "string"},
    },
    "required": ["score", "confidence", "evidence_ids", "reason"],
}

# What llama.cpp's grammar enforces: the same shape, with short reasons and few ids, so a reply
# always ends well inside max_tokens (an untrained model otherwise writes until it is cut off).
GRAMMAR_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "score": {"type": "number", "minimum": 0, "maximum": 5},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "evidence_ids": {"type": "array", "items": {"type": "string", "maxLength": 40}, "maxItems": 6},
        "reason": {"type": "string", "maxLength": 400},
    },
    "required": ["score", "confidence", "evidence_ids", "reason"],
}

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


class BadReply(ValueError):
    """The model answered, but not with a usable score."""


@dataclass
class Reply:
    score: float
    confidence: float
    evidence_ids: list[str]
    reason: str
    dropped_ids: list[str]


def parse_reply(text: str, allowed_ids: list[str]) -> Reply:
    """Parse and check one reply. Ids the request did not offer are dropped, never passed on."""
    raw = _FENCE.sub("", text.strip())
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise BadReply("reply has no JSON object")
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as e:
        raise BadReply(f"invalid JSON: {e.msg}") from e
    if not isinstance(data, dict):
        raise BadReply("reply is not a JSON object")
    try:
        score = float(data["score"])
        confidence = float(data.get("confidence", 0.5))
    except (KeyError, TypeError, ValueError) as e:
        raise BadReply("score or confidence missing or not a number") from e
    if not 0 <= score <= 5:
        raise BadReply(f"score {score} outside 0-5")
    confidence = min(max(confidence, 0.0), 1.0)
    ids = data.get("evidence_ids") or []
    if not isinstance(ids, list):
        raise BadReply("evidence_ids is not a list")
    allowed = set(allowed_ids)
    kept = [str(i) for i in ids if str(i) in allowed]
    dropped = [str(i) for i in ids if str(i) not in allowed]
    reason = str(data.get("reason") or "").strip()
    if not reason:
        raise BadReply("reason is empty")
    return Reply(round(score * 2) / 2, confidence, kept, reason[:600], dropped)


@dataclass
class Completion:
    text: str
    tokens_in: int
    tokens_out: int


class LlamaClient:
    """Client for a llama.cpp server holding the fine-tuned GGUF."""

    def __init__(self, base_url: str, http: httpx.AsyncClient, max_tokens: int = 400) -> None:
        self.base = base_url.rstrip("/")
        self.http = http
        self.max_tokens = max_tokens

    async def ready(self) -> bool:
        try:
            r = await self.http.get(f"{self.base}/health", timeout=3.0)
        except httpx.HTTPError:
            return False
        return r.status_code == 200

    async def complete(self, system: str, user: str) -> Completion:
        body = {
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.0,
            "max_tokens": self.max_tokens,
            # llama.cpp turns the schema into a grammar, so the reply is valid JSON in this shape.
            "response_format": {"type": "json_object", "schema": GRAMMAR_SCHEMA},
        }
        r = await self.http.post(f"{self.base}/v1/chat/completions", json=body)
        r.raise_for_status()
        data = r.json()
        usage = data.get("usage") or {}
        return Completion(
            text=data["choices"][0]["message"]["content"] or "",
            tokens_in=int(usage.get("prompt_tokens", 0)),
            tokens_out=int(usage.get("completion_tokens", 0)),
        )
