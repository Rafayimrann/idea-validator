import json
from pathlib import Path

from ingestion_job.__main__ import load_cards


def line(n: int, source: str = "hackernews", **kw: object) -> str:
    d: dict[str, object] = {
        "id": f"card_{n:08d}",
        "name": f"P{n}",
        "source": source,
        "url": f"https://example.org/{n}",
        "fetched_at": "2026-11-01T00:00:00Z",
        "text": "t",
    }
    d.update(kw)
    return json.dumps(d)


def test_load_dedupes_and_drops_invalid(tmp_path: Path) -> None:
    (tmp_path / "a.jsonl").write_text("\n".join([line(1), line(2), "{not json", line(1)]) + "\n")
    (tmp_path / "b.jsonl").write_text("\n".join([line(3, "github"), line(2), line(4, id="bad id")]) + "\n")
    by_source, dropped = load_cards(sorted(tmp_path.glob("*.jsonl")))
    assert [c.id for c in by_source["hackernews"]] == ["card_00000001", "card_00000002"]
    assert [c.id for c in by_source["github"]] == ["card_00000003"]
    assert dropped == 4  # bad json, duplicate url (x2), invalid id
