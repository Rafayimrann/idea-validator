"""Write schemas/*.json from the Pydantic models.

python -m contracts.export_schemas            # write
python -m contracts.export_schemas --check    # CI: fail if schemas/ is out of date
"""

import argparse
import json
import sys
from pathlib import Path

from pydantic.json_schema import models_json_schema

from contracts import EXPORTED_MODELS, SCHEMA_VERSION


def render() -> dict[str, str]:
    files: dict[str, str] = {}
    for model in EXPORTED_MODELS:
        schema = model.model_json_schema(mode="validation")  # type: ignore[attr-defined]
        files[f"{model.__name__}.json"] = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    _, bundle = models_json_schema(
        [(m, "validation") for m in EXPORTED_MODELS],  # type: ignore[misc]
        title="IdeaValidatorContracts",
    )
    bundle["$comment"] = f"schema version {SCHEMA_VERSION}; generated, do not edit"
    files["contracts.bundle.json"] = json.dumps(bundle, indent=2, sort_keys=True) + "\n"
    return files


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="schemas")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    out = Path(args.out)
    files = render()
    if args.check:
        stale = [n for n, c in files.items() if not (out / n).exists() or (out / n).read_text(encoding="utf-8") != c]
        extra = {p.name for p in out.glob("*.json")} - set(files)
        if stale or extra:
            print(f"schemas/ out of date: {sorted(stale) + sorted(extra)}", file=sys.stderr)
            print("run: python -m contracts.export_schemas", file=sys.stderr)
            return 1
        print(f"{len(files)} schema files up to date")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.json"):
        if old.name not in files:
            old.unlink()
    for name, content in files.items():
        (out / name).write_text(content, encoding="utf-8")
    print(f"wrote {len(files)} files to {out}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
