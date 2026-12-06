"""M12 Critic: does the cited evidence support a claim?

Two checks, in order:
  1. ids exist: every cited id must be in the evidence the run actually retrieved (or in the
     knowledge base). A claim citing no real evidence is unsupported, whatever it says.
  2. support: the hosted model judges whether the quoted text states or clearly shows the claim
     (prompt critic@v1). Without a model, a conservative word-overlap rule decides.
"""

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from contracts import EvidenceItem, LLMResponse
from svc_common.prompts import Registry, registry

log = logging.getLogger("critic")
OVERLAP_MIN = 0.6  # share of a claim's key words that must appear in its quotes (fallback rule)
_STOP = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "are",
    "was",
    "were",
    "has",
    "have",
    "been",
    "will",
    "would",
    "could",
    "should",
    "their",
    "there",
    "they",
    "them",
    "than",
    "then",
    "into",
    "about",
    "already",
    "idea",
    "product",
    "products",
    "users",
    "user",
    "many",
    "more",
    "most",
    "some",
    "very",
    "also",
    "only",
}


class LLM(Protocol):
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
    ) -> LLMResponse: ...


@dataclass
class ClaimToJudge:
    claim_id: str
    text: str
    evidence_ids: list[str]


@dataclass
class Judgement:
    claim_id: str
    supported: bool
    reason: str
    missing_ids: list[str]


class _Result(BaseModel):
    claim_id: str
    supported: bool
    reason: str


class _Results(BaseModel):
    results: list[_Result]


SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "claim_id": {"type": "string"},
                    "supported": {"type": "boolean"},
                    "reason": {"type": "string"},
                },
                "required": ["claim_id", "supported", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}


def content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) >= 4 and w not in _STOP}


def overlap_supported(claim: str, quotes: Sequence[str]) -> tuple[bool, str]:
    """Conservative fallback: most of the claim's key words must appear in what it cites. Sharing
    a topic is not enough ("piano keyboards are dangerous" vs a post about a piano trainer)."""
    claim = re.sub(r"^\[[a-z_]+\]\s*", "", claim)  # drop the [dimension] label
    words = content_words(claim)
    if not words:
        return False, "the claim has no checkable content"
    found = words & content_words(" ".join(quotes))
    ratio = len(found) / len(words)
    ok = ratio >= OVERLAP_MIN
    return ok, f"{len(found)} of {len(words)} key words appear in the cited evidence ({'enough' if ok else 'too few'})"


class Critic:
    def __init__(self, tools: LLM | None, reg: Registry | None = None) -> None:
        self.tools = tools
        self.reg = reg or registry()
        self.model = "overlap-rule@v1"

    async def judge(
        self, claims: list[ClaimToJudge], evidence: list[EvidenceItem], run_id: str = ""
    ) -> list[Judgement]:
        by_id = {e.evidence_id: e for e in evidence}
        out: dict[str, Judgement] = {}
        to_judge: list[tuple[ClaimToJudge, list[EvidenceItem]]] = []
        for c in claims:
            missing = [i for i in c.evidence_ids if i not in by_id]
            cited = [by_id[i] for i in c.evidence_ids if i in by_id]
            if not cited:
                why = "cites no evidence" if not c.evidence_ids else "cites evidence that was never retrieved"
                out[c.claim_id] = Judgement(c.claim_id, False, why, missing)
            else:
                to_judge.append((c, cited))
                out[c.claim_id] = Judgement(c.claim_id, False, "", missing)
        if to_judge:
            verdicts = await self._model_judge(to_judge, run_id) if self.tools else None
            for c, cited in to_judge:
                if verdicts is not None and c.claim_id in verdicts:
                    ok, why = verdicts[c.claim_id]
                else:
                    ok, why = overlap_supported(c.text, [e.quote for e in cited])
                out[c.claim_id].supported = ok
                out[c.claim_id].reason = why
        return [out[c.claim_id] for c in claims]

    async def _model_judge(
        self, items: list[tuple[ClaimToJudge, list[EvidenceItem]]], run_id: str
    ) -> dict[str, tuple[bool, str]] | None:
        assert self.tools is not None
        blocks = []
        for c, cited in items:
            quotes = "\n".join(f"  [{e.evidence_id}] {e.quote}" for e in cited)
            blocks.append(f"CLAIM {c.claim_id}: {c.text}\n<evidence>\n{quotes}\n</evidence>")
        p = self.reg.get("critic")
        system, user = p.render(claims="\n\n".join(blocks))
        try:
            resp = await self.tools.llm(system, user, json_schema=SCHEMA, max_tokens=800, run_id=run_id or None)
            parsed = _Results.model_validate(json.loads(resp.text))
        except (ValidationError, ValueError) as e:
            log.warning("critic reply unusable (%s); using the overlap rule", e)
            return None
        except Exception as e:
            log.warning("critic model unavailable (%s); using the overlap rule", e)
            return None
        self.model = resp.model
        return {r.claim_id: (r.supported, r.reason) for r in parsed.results}


def to_dict(j: Judgement) -> dict[str, Any]:
    return {"claim_id": j.claim_id, "supported": j.supported, "reason": j.reason, "missing_ids": j.missing_ids}
