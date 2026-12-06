"""Orchestrator settings: run budgets and debate limits from config/budgets.yaml (a ConfigMap)."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "budgets.yaml"


@dataclass(frozen=True)
class Budgets:
    validate_tokens: int
    validate_max_steps: int
    deep_search_pages: int
    discover_tokens: int
    discover_max_steps: int
    max_rounds: int
    ideas_per_round: int
    target_survivors: int
    defeat_threshold: int
    tokens_per_validation: int
    ask_above_fraction: float
    verdict_ttl_s: int
    step_ttl_s: int

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Budgets":
        v, d, a, c = raw["validate"], raw["discover"], raw["approval"], raw["cache"]
        if not 1 <= int(d["max_rounds"]) <= 3:
            raise ValueError("discover.max_rounds must be 1..3 (Description §3.1)")
        return cls(
            validate_tokens=int(v["tokens"]),
            validate_max_steps=int(v["max_steps"]),
            deep_search_pages=int(v["deep_search_pages"]),
            discover_tokens=int(d["tokens"]),
            discover_max_steps=int(d["max_steps"]),
            max_rounds=int(d["max_rounds"]),
            ideas_per_round=int(d["ideas_per_round"]),
            target_survivors=int(d["target_survivors"]),
            defeat_threshold=int(d["defeat_threshold"]),
            tokens_per_validation=int(d["tokens_per_validation"]),
            ask_above_fraction=float(a["ask_above_fraction"]),
            verdict_ttl_s=int(c["verdict_ttl_s"]),
            step_ttl_s=int(c["step_ttl_s"]),
        )

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Budgets":
        p = Path(path) if path else Path(os.environ.get("BUDGETS_CONFIG") or DEFAULT_PATH)
        return cls.from_dict(yaml.safe_load(p.read_text(encoding="utf-8")))
