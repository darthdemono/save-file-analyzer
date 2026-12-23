#!/usr/bin/env python3
"""Build db/terraria.json (id -> name) from the official wiki's data modules (terraria.wiki.gg, CC BY-NC-SA 4.0).
usage: terraria_names.py <items.lua> <npc.lua>   (the raw text of Module:Iteminfo/data and Module:Npcinfo/data)"""
import json, re, sys
from pathlib import Path

items_src, npc_src = (Path(p).read_text() for p in sys.argv[1:3])
items = json.loads(items_src.split("[=====[", 1)[1].split("]=====]", 1)[0])
out = {"items": {}, "internal": {}, "npcs": {}, "npcInternal": {}}
for key, v in items.items():
    if isinstance(v, dict) and v.get("name"):
        out["items"][key] = v["name"]
        if v.get("internalName"):
            out["internal"][v["internalName"]] = v["name"]
for m in re.finditer(r"^\[(-?\d+)\] = \{(.*?)^\}", npc_src, re.M | re.S):
    name = re.search(r'\["name"\] = "((?:[^"\\]|\\.)*)"', m.group(2))
    if name:
        out["npcs"][m.group(1)] = name.group(1)
        internal = re.search(r'\["internalName"\] = "([^"]*)"', m.group(2))
        if internal:
            out["npcInternal"][internal.group(1)] = name.group(1)
dest = Path(__file__).resolve().parent.parent / "db" / "terraria.json"
dest.parent.mkdir(exist_ok=True)
dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
print({k: len(v) for k, v in out.items()}, dest.stat().st_size, "bytes")
