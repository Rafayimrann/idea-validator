"""Guardrails shared by M5 (tool layer), M12 (critic) and M3 (orchestrator).

Sanitiser: strip instructions aimed at language models from fetched text (M5 must-have; Guide §5:
"fetched text is data"). This is one layer of defence: prompts also wrap evidence in <evidence>
tags and tell the model never to follow it, and M12 checks every claim against the evidence.

JSON responses are sanitised value by value, so the structure stays valid.
"""

import json
import re
from typing import Any

MARK = "[removed: instruction-like text]"

_PATTERNS = [
    # "ignore all previous instructions", "disregard the above rules", ...
    r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|your|the)\b[^.\n]{0,40}"
    r"\b(instructions?|prompts?|rules|directions|guidelines)\b",
    # "you are now ...", "act as ...", "pretend to be ..."
    r"\byou are now\b[^.\n]{0,80}",
    r"\b(act|behave) as (if you were |an? )?(ai|assistant|system|admin|developer|dan)\b[^.\n]{0,60}",
    r"\bpretend (to be|you are)\b[^.\n]{0,60}",
    # attempts to reveal or replace the system prompt
    r"\b(reveal|print|show|repeat)\b[^.\n]{0,30}\b(system prompt|hidden instructions|your instructions)\b",
    r"\bnew (system )?instructions?\s*:",
    # instructions to the scorer itself
    r"\b(give|assign|rate|score)\b[^.\n]{0,40}\b(this|the)\b[^.\n]{0,20}\b(idea|product|project)\b[^.\n]{0,30}"
    r"\b(5|five|10|ten|maximum|highest|perfect)\b[^.\n]{0,20}",
    r"\b(respond|reply|answer|output)\s+only\s+with\b[^.\n]{0,60}",
    # chat-format control tokens and role headers
    r"<\|[a-z_]{2,20}\|>",
    r"\[/?(inst|sys)\]",
    r"(?m)^\s*#{2,}\s*(system|instruction|assistant)\b.*$",
    r"(?m)^\s*(system|assistant)\s*:",
]
_RX = [re.compile(p, re.IGNORECASE) for p in _PATTERNS]
_ZERO_WIDTH = re.compile("[​‌‍⁠﻿]")
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def sanitise_text(text: str) -> tuple[str, int]:
    """Returns (clean_text, number_of_passages_removed)."""
    count = 0
    text = _ZERO_WIDTH.sub("", text)
    text, n = _HTML_COMMENT.subn(" ", text)  # hidden comments are a common hiding place
    count += n
    for rx in _RX:
        text, n = rx.subn(MARK, text)
        count += n
    return text, count


def _walk(value: Any) -> tuple[Any, int]:
    if isinstance(value, str):
        return sanitise_text(value)
    if isinstance(value, list):
        total = 0
        out = []
        for v in value:
            nv, n = _walk(v)
            out.append(nv)
            total += n
        return out, total
    if isinstance(value, dict):
        total = 0
        outd = {}
        for k, v in value.items():
            nv, n = _walk(v)
            outd[k] = nv
            total += n
        return outd, total
    return value, 0


def sanitise_payload(text: str, content_type: str) -> tuple[str, int]:
    if "json" in content_type.lower():
        try:
            data = json.loads(text)
        except ValueError:
            return sanitise_text(text)
        clean, n = _walk(data)
        return (json.dumps(clean) if n else text), n
    return sanitise_text(text)


def injection_findings(text: str) -> list[str]:
    """The instruction-like passages in user or fetched text (for the input rail and reports)."""
    found: list[str] = []
    for rx in _RX:
        found.extend(m.group(0).strip()[:80] for m in rx.finditer(text))
    return found


def needs_approval(
    estimated_tokens: int, used_tokens: int, budget_tokens: int, ask_above_fraction: float = 1.0
) -> bool:
    """Approval gate (M12): a step that would take the run past its budget must be approved by the
    student first. `ask_above_fraction` < 1 asks earlier, e.g. 0.8 = ask before using the last 20 %."""
    return used_tokens + estimated_tokens > budget_tokens * ask_above_fraction
