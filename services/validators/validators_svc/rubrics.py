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
            r = Rubric.model_validate(yaml.safe_load((d / f"{dim.value}.yaml").read_text()))
            if r.dimension != dim:
                raise ValueError(f"{dim.value}.yaml declares dimension {r.dimension}")
            rubrics[dim] = r
        scorers = {name: [Dimension(x) for x in dims] for name, dims in index["scorers"].items()}
        owned = [d for dims in scorers.values() for d in dims]
        if sorted(owned) != sorted(Dimension):
            raise ValueError("every dimension must be owned by exactly one scorer")
        return cls(set_version=str(index["set_version"]), rubrics=rubrics, scorers=scorers)
