"""Rubric registry: rubrics/<dimension>@v<N>.yaml, with rubrics/index.yaml choosing the active
version of each dimension. Older versions stay in the folder so earlier runs can be replayed."""

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

from contracts import Dimension, Rubric

DEFAULT_DIR = Path(__file__).resolve().parents[3] / "rubrics"


@dataclass(frozen=True)
class RubricSet:
    set_version: str
    rubrics: dict[Dimension, Rubric]
    scorers: dict[str, list[Dimension]]

    @classmethod
    def load(cls, directory: str | Path | None = None) -> "RubricSet":
        d = Path(directory) if directory else Path(os.environ.get("RUBRICS_DIR") or DEFAULT_DIR)
        index = yaml.safe_load((d / "index.yaml").read_text())
        rubrics = {}
        for dim in Dimension:
            version = int(index["active"][dim.value])
            path = d / f"{dim.value}@v{version}.yaml"
            if not path.exists():  # Kubernetes ConfigMap keys cannot contain "@" (scripts/deploy.sh)
                path = d / f"{dim.value}_v{version}.yaml"
            r = Rubric.model_validate(yaml.safe_load(path.read_text()))
            if r.dimension != dim or r.version != version:
                raise ValueError(f"{path.name} declares {r.dimension.value}@v{r.version}")
            rubrics[dim] = r
        scorers = {name: [Dimension(x) for x in dims] for name, dims in index["scorers"].items()}
        owned = [d for dims in scorers.values() for d in dims]
        if sorted(owned) != sorted(Dimension):
            raise ValueError("every dimension must be owned by exactly one scorer")
        return cls(set_version=str(index["set_version"]), rubrics=rubrics, scorers=scorers)


def render_rubric(r: Rubric, with_examples: bool = True) -> str:
    lines = [f"RUBRIC {r.ref}"]
    lines += [f"  {k}: {v}" for k, v in sorted(r.anchors.items(), reverse=True)]
    if with_examples and r.examples:
        lines.append("  Examples:")
        lines += [f"    score {e.expected.get('score')}: {e.input}" for e in r.examples]
    return "\n".join(lines)
