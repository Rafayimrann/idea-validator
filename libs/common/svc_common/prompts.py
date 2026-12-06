"""Prompt registry: versioned prompt files in prompts/ (a ConfigMap on Kubernetes).

    p = registry().get("skeptic")          # the active version, e.g. skeptic@v1
    system, user = p.render(title=..., text=..., evidence=...)
    trace / verdict record p.id

Templates use str.format placeholders; literal braces are written {{ }}.
"""

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

DEFAULT_DIR = Path(__file__).resolve().parents[3] / "prompts"


@dataclass(frozen=True)
class Prompt:
    id: str
    system: str
    user: str

    def render(self, **values: object) -> tuple[str, str]:
        return self.system.format(**values).strip(), self.user.format(**values).strip()


@dataclass(frozen=True)
class Registry:
    set_version: str
    prompts: dict[str, Prompt]
    active: dict[str, str]

    def get(self, name: str) -> Prompt:
        return self.prompts[self.active[name]]

    def by_id(self, prompt_id: str) -> Prompt:
        return self.prompts[prompt_id]


def load(directory: str | Path | None = None) -> Registry:
    d = Path(directory) if directory else Path(os.environ.get("PROMPTS_DIR") or DEFAULT_DIR)
    index = yaml.safe_load((d / "index.yaml").read_text(encoding="utf-8"))
    prompts: dict[str, Prompt] = {}
    # name@vN.yaml in the repository; name_vN.yaml in a Kubernetes ConfigMap, whose keys cannot
    # contain "@" (scripts/deploy.sh renames them).
    for f in sorted(p for p in d.glob("*.yaml") if p.name != "index.yaml"):
        raw = yaml.safe_load(f.read_text(encoding="utf-8"))
        if f.stem not in (raw["id"], raw["id"].replace("@", "_")):
            raise ValueError(f"{f.name}: id {raw['id']} does not match the file name")
        prompts[raw["id"]] = Prompt(id=raw["id"], system=raw["system"], user=raw["user"])
    active = {k: str(v) for k, v in index["active"].items()}
    missing = [v for v in active.values() if v not in prompts]
    if missing:
        raise ValueError(f"active prompts without a file: {missing}")
    return Registry(set_version=str(index["set_version"]), prompts=prompts, active=active)


@lru_cache(maxsize=1)
def registry() -> Registry:
    return load()
