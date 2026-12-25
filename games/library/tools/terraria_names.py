#!/usr/bin/env python3
"""Build db/terraria.json (id -> name) from the official wiki's data modules (terraria.wiki.gg, CC BY-NC-SA 4.0).
usage: terraria_names.py <items.lua> <npc.lua> [tiles*.html walls.html buffs.html prefixes.html]
(the raw text of Module:Iteminfo/data and Module:Npcinfo/data; rendered HTML of the Tile_IDs/Part1..9, Wall_IDs, Buff_IDs and Prefix_IDs pages)"""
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
out.update(tiles={}, walls={}, buffs={}, prefixes={})
for page in sys.argv[3:]:
    html = Path(page).read_text()
    name = Path(page).name.lower()  # save the pages as tiles1.html .. tiles9.html, walls.html, buffs.html, prefixes.html
    into = out[next(k for k in ("tiles", "walls", "buffs", "prefixes") if name.startswith(k))]
    wanted = r'<span class="gameText">([^<]+)</span>' if into is out["prefixes"] else r"<code>(\w+)</code>"
    for row in re.split(r"<tr[ >]", html):
        number, code = re.search(r"<td[^>]*>\s*(\d+)\s*</td>", row), re.search(wanted, row)
        if number and code:  # rows without their own internal name share the one above them
            into.setdefault(number.group(1), code.group(1))
dest = Path(__file__).resolve().parent.parent / "db" / "terraria.json"
dest.parent.mkdir(exist_ok=True)
dest.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
print({k: len(v) for k, v in out.items()}, dest.stat().st_size, "bytes")
