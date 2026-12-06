"""The labelled set (Phase 2 step 1): ~40 ideas with a profile each, labelled GO / PIVOT / NO-GO /
INSUFFICIENT_EVIDENCE independently by both members, then resolved. It is excluded from all
training data (the fine-tuning dataset builder reads the ids from here)."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from contracts import VerdictLabel

DEFAULT = Path(__file__).resolve().parents[3] / "eval" / "labelled" / "ideas.yaml"
LABELS = [v.value for v in VerdictLabel]


@dataclass
class LabelledIdea:
    id: str
    title: str
    text: str
    profile: dict[str, Any]
    label: str | None
    label_a: str | None = None
    label_b: str | None = None
    answers: dict[str, str] = field(default_factory=dict)
    notes: str = ""


def load(path: str | Path | None = None) -> list[LabelledIdea]:
    raw = yaml.safe_load(Path(path or DEFAULT).read_text(encoding="utf-8"))
    out: list[LabelledIdea] = []
    seen: set[str] = set()
    for i, row in enumerate(raw.get("ideas") or []):
        where = f"ideas[{i}]"
        for k in ("id", "title", "text", "profile"):
            if not row.get(k):
                raise ValueError(f"{where}: '{k}' is required")
        if row["id"] in seen:
            raise ValueError(f"{where}: duplicate id {row['id']}")
        seen.add(row["id"])
        for k in ("label", "label_a", "label_b"):
            if row.get(k) is not None and row[k] not in LABELS:
                raise ValueError(f"{where}: {k} must be one of {LABELS}, got {row[k]!r}")
        out.append(
            LabelledIdea(
                id=str(row["id"]),
                title=str(row["title"]),
                text=str(row["text"]),
                profile=dict(row["profile"]),
                label=row.get("label"),
                label_a=row.get("label_a"),
                label_b=row.get("label_b"),
                answers={str(k): str(v) for k, v in (row.get("answers") or {}).items()},
                notes=str(row.get("notes") or ""),
            )
        )
    return out


def agreement(ideas: list[LabelledIdea]) -> dict[str, Any]:
    """Raw agreement and Cohen's kappa between the two labellers, before resolution."""
    pairs = [(i.label_a, i.label_b) for i in ideas if i.label_a and i.label_b]
    n = len(pairs)
    if n == 0:
        return {"n": 0, "agreement": None, "kappa": None}
    po = sum(a == b for a, b in pairs) / n
    pe = sum((sum(a == c for a, _ in pairs) / n) * (sum(b == c for _, b in pairs) / n) for c in LABELS)
    kappa = None if pe == 1 else round((po - pe) / (1 - pe), 3)
    return {"n": n, "agreement": round(po, 3), "kappa": kappa}
