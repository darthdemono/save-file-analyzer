#!/usr/bin/env python3
"""Build db/subnautica.json (tech ids, prefab class ids, learnable blueprints) from downloaded community lists.

  python3 tools/subnautica_names.py TechType.cs SN1-PrefabPaths.json subnautica_items.tsv subnautica_blueprints.tsv

TechType.cs: Sprinter31/Subnautica_Autosplitter (MIT), Livesplit.Subnautica/Enums
SN1-PrefabPaths.json: SubnauticaModding/Nautilus (GPL-3.0), Nautilus/Documentation/resources
the two .tsv files: Lucasifium/universal-save-editor (GPL-3.0), src/fmt/data
The names are the game's own, so the built file stays local and uncommitted."""
import json, re, sys
from pathlib import Path


def rows(path):
    return [line.split("\t") for line in Path(path).read_text(encoding="utf-8-sig").splitlines() if line and not line.startswith("#")]


def build(tech_cs, prefabs, items, blueprints):
    words = lambda s: re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", s.replace("_", " "))
    enum = re.findall(r"(?m)^\s*(\w+)\s*=\s*(\d+)", Path(tech_cs).read_text(encoding="utf-8-sig"))
    tech = {number: words(name) for name, number in enum}
    learnable = {r[0]: r[1] for r in rows(blueprints)}
    tech.update(learnable)
    paths = json.loads(Path(prefabs).read_text(encoding="utf-8-sig"))
    classes = {k: words(v.rsplit("/", 1)[-1].removesuffix(".prefab")) for k, v in paths.items()}
    classes.update({r[0]: r[3] for r in rows(items)})
    return {"tech": tech, "classes": classes, "blueprints": sorted(learnable, key=int)}


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    out = Path(__file__).resolve().parents[1] / "db" / "subnautica.json"
    data = build(*sys.argv[1:])
    out.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"{out}: " + ", ".join(f"{len(v)} {k}" for k, v in data.items()))
