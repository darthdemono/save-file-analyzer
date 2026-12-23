#!/usr/bin/env python3
"""Build db/ck2_names.json from your own Crusader Kings II install: traits in load order, dynasty names, English text.

  python3 tools/ck2_names.py "<.../steamapps/common/Crusader Kings II>" [mod folder...]

The table is the game's own data, so it is not committed; the reader works without it."""
import json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import paradox as P

OUT = Path(__file__).resolve().parent.parent / "db" / "ck2_names.json"


def entries(folders, sub):
    """(key, {field: value}) of every top level block in the *.txt files of one folder, in load order."""
    files = {}
    for folder in folders:  # a later folder replaces a file of the same name, as mods do
        files.update({p.name: p for p in Path(folder, *sub.split("/")).glob("*.txt")})
    for name in sorted(files):
        doc = P.Text(re.sub(rb"#[^\n]*", b"", files[name].read_bytes()))
        for key, block in doc.items(doc.root):
            if key is not None and isinstance(block, P.Block):
                yield key, {k: v for k, v in doc.items(block) if k is not None}


def build(folders):
    loc = {}
    for folder in folders:
        for path in sorted(Path(folder, "localisation").glob("*.csv")):
            for line in path.read_bytes().decode("cp1252", "replace").splitlines():
                key, _, rest = line.partition(";")
                text = rest.partition(";")[0]
                if key and text and not key.startswith("#") and len(text) <= 80:
                    loc.setdefault(key, text)
    return {"traits": [key for key, _ in entries(folders, "common/traits")],
            "dynasties": {key: v["name"] for key, v in entries(folders, "common/dynasties") if "name" in v},
            "loc": loc}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    table = build(sys.argv[1:])
    if not table["traits"]:
        sys.exit("no common/traits under that folder")
    OUT.write_text(json.dumps(table, ensure_ascii=False))
    print(f"{OUT}: {len(table['traits'])} traits, {len(table['dynasties'])} dynasties, {len(table['loc'])} texts")
