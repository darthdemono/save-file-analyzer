#!/usr/bin/env python3
"""Build db/anno1404.json (building, house and goods names by GUID) from the params.json of
github.com/NiHoel/Anno1404UXEnhancer (Apache-2.0): assets/texts/params.json."""
import json, sys
from pathlib import Path

SECTIONS = ("factories", "publicBuildings", "residenceBuildings", "products", "populationLevels", "traders")

src = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
names = {}
for section in SECTIONS:
    for entry in src[section]:
        label = entry.get("locaText", {}).get("english") or entry.get("name")
        if label:
            names[str(entry["guid"])] = label
out = Path(__file__).resolve().parent.parent / "db" / "anno1404.json"
out.write_text(json.dumps(names, indent=0, sort_keys=True, ensure_ascii=False) + "\n")
print(out, len(names))
