"""Name niches and describe gaps with the hosted model (through M5), falling back to keywords."""

import json
import logging
import os
from typing import Protocol

from pydantic import BaseModel, Field, ValidationError

from contracts import LLMResponse
from svc_common.prompts import registry

log = logging.getLogger("analyst.naming")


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


class NicheLabel(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    description: str = Field(min_length=5, max_length=400)


NAME_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {"name": {"type": "string"}, "description": {"type": "string"}},
    "required": ["name", "description"],
    "additionalProperties": False,
}


def fallback_name(keywords: list[str]) -> str:
    words = [k for k in keywords if k.isalpha()][:3]
    return " ".join(w.capitalize() for w in words) or "Unnamed niche"


async def name_niche(tools: LLM | None, keywords: list[str], titles: list[str]) -> tuple[str, str, str]:
    """Returns (name, description, label_source)."""
    fallback = (fallback_name(keywords), f"Products about {', '.join(keywords[:5])}.", "keywords")
    if tools is None:
        return fallback
    system, user = (
        registry()
        .get("niche_namer")
        .render(keywords=", ".join(keywords), titles="\n".join(f"- {t}" for t in titles[:10]))
    )
    try:
        resp = await tools.llm(
            system, user, json_schema=NAME_SCHEMA, max_tokens=200, model=os.environ.get("LLM_BULK_MODEL") or None
        )
        label = NicheLabel.model_validate(json.loads(resp.text))
        return label.name.strip(), label.description.strip(), "llm"
    except (ValidationError, ValueError) as e:
        log.warning("niche naming reply unusable (%s); using keywords", e)
    except Exception as e:
        log.warning("niche naming unavailable (%s); using keywords", e)
    return fallback
