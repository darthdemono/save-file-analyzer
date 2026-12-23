#!/usr/bin/env python3
"""Build db/civ6.json (type names, English names, table row order) from the lookup file of the MIT-licensed
callanriggs/civ6-chronicle project, pinned to one commit. Game data (c) Firaxis Games / 2K.

  civ6_names.py                 download and build
  civ6_names.py lookups.json    build from a copy already on disk
"""
import json
import sys
import urllib.request
from pathlib import Path

COMMIT = "c4f38669deaaed159d381d4f4e6512b7cbd251dc"
SOURCE = f"https://raw.githubusercontent.com/callanriggs/civ6-chronicle/{COMMIT}/src/civ6chronicle/data/lookups.json"
LICENCE = "MIT License, Copyright (c) 2026 Callan Riggs. Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the \"Software\"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions: The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software. THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND."

# Wonders from DLC the source install did not have (Civilization Wiki, "List of wonders in Civ6" and each wonder's page).
DLC_WONDERS = [f"BUILDING_{n}" for n in ("ANGKOR_WAT", "APADANA", "BIOSPHERE", "ETEMENANKI", "HALICARNASSUS_MAUSOLEUM",
                                        "JEBEL_BARKAL", "STATUE_OF_ZEUS", "TORRE_DE_BELEM")]

DLC_NATURAL_WONDERS = [f"FEATURE_{n}" for n in ("BERMUDA_TRIANGLE", "FOUNTAIN_OF_YOUTH", "HA_LONG_BAY", "PAITITI")]

if len(sys.argv) > 1:
    raw = Path(sys.argv[1]).read_bytes()
else:
    with urllib.request.urlopen(SOURCE, timeout=60) as r:
        raw = r.read()
d = json.loads(raw)
kinds = {}
for name, kind in d["types"].values():
    kinds.setdefault(kind.removeprefix("KIND_"), []).append(name)
out = {
    "_source": SOURCE, "_licence": LICENCE, "_game_data": "Names are from Sid Meier's Civilization VI, (c) Firaxis Games / 2K.",
    "kinds": {k: sorted(v) for k, v in sorted(kinds.items())},
    "names": d["names"], "rows": d["rows"], "city_names": d["city_names"], "map_sizes": d["map_sizes"],
    "wonders": sorted(set(d["wonders"]) | set(DLC_WONDERS)), "natural_wonders": sorted(set(d["natural_wonders"]) | set(DLC_NATURAL_WONDERS)), "great_person_classes": d["great_person_classes"],
}
path = Path(__file__).resolve().parents[1] / "db" / "civ6.json"
path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), sort_keys=True))
print(f"{path.name}: {path.stat().st_size:,} bytes, {sum(map(len, kinds.values()))} types")
