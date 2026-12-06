"""Load and validate the verdict rules (config/verdict.yaml, mounted from a ConfigMap)."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from contracts import ALL_DIMENSIONS, Dimension, Goal, Thresholds

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "verdict.yaml"


@dataclass(frozen=True)
class EngineConfig:
    engine_version: str
    weights_version: str
    thresholds: Thresholds
    confidence_min: float
    confidence_mean_weight: float
    confidence_source_weight: float
    confidence_source_cap: int
    min_sources: int
    min_platforms: int
    duplicate_min_differentiation: float
    weight_delta: float
    score_delta: float
    whatif_step: float
    whatif_max_suggestions: int
    whatif_max_pair_delta: float
    penalty_per_objection: float
    max_penalty: float
    confidence_penalty: float
    presets: dict[Goal, dict[Dimension, float]]

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "EngineConfig":
        presets: dict[Goal, dict[Dimension, float]] = {}
        for goal_name, row in raw["weights"].items():
            weights = {Dimension(k): float(v) for k, v in row.items()}
            validate_weights(weights, where=f"weights.{goal_name}")
            presets[Goal(goal_name)] = weights
        missing_goals = set(Goal) - set(presets)
        if missing_goals:
            raise ValueError(f"no weights for goals: {sorted(missing_goals)}")
        t = Thresholds(**raw["thresholds"])
        if not (0 <= t.T_no <= t.T_go <= 100):
            raise ValueError("thresholds must satisfy 0 <= T_no <= T_go <= 100")
        c = raw["confidence"]
        g = raw["gates"]
        s = raw["sensitivity"]
        w = raw["whatif"]
        ch = raw.get("challenge", {})
        return cls(
            engine_version=raw["engine_version"],
            weights_version=raw["weights_version"],
            thresholds=t,
            confidence_min=float(c["min"]),
            confidence_mean_weight=float(c["mean_weight"]),
            confidence_source_weight=float(c["source_weight"]),
            confidence_source_cap=int(c["source_cap"]),
            min_sources=int(g["evidence"]["min_sources"]),
            min_platforms=int(g["evidence"]["min_platforms"]),
            duplicate_min_differentiation=float(g["duplicate"]["min_differentiation"]),
            weight_delta=float(s["weight_delta"]),
            score_delta=float(s["score_delta"]),
            whatif_step=float(w["step"]),
            whatif_max_suggestions=int(w["max_suggestions"]),
            whatif_max_pair_delta=float(w["max_pair_delta"]),
            penalty_per_objection=float(ch.get("penalty_per_objection", 0.5)),
            max_penalty=float(ch.get("max_penalty", 1.0)),
            confidence_penalty=float(ch.get("confidence_penalty", 0.1)),
            presets=presets,
        )

    @classmethod
    def load(cls, path: str | Path | None = None) -> "EngineConfig":
        p = Path(path) if path else Path(os.environ.get("VERDICT_CONFIG") or DEFAULT_PATH)
        with p.open() as f:
            return cls.from_dict(yaml.safe_load(f))


def validate_weights(weights: dict[Dimension, float], where: str = "weights") -> None:
    if set(weights) != set(ALL_DIMENSIONS):
        raise ValueError(f"{where}: need exactly the six dimensions, got {sorted(weights)}")
    if any(v < 0 for v in weights.values()):
        raise ValueError(f"{where}: weights must be >= 0")
    total = sum(weights.values())
    if abs(total - 100) > 0.01:
        raise ValueError(f"{where}: weights must add to 100, got {total}")
