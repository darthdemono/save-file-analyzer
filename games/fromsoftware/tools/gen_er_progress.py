"""Build db_er/progress.json from published flag, region, map and block tables.

Run: python3 tools/gen_er_progress.py <dir>, where <dir> holds these files:
  zflags.ts     zebbedaja/er-save-parser src/event-flags.ts (MIT)
  map-names.ts  zebbedaja/er-save-parser src/map-names.ts (MIT)
  bst.txt       ClayAmore/ER-Save-Lib src/res/eventflag_bst.txt (the game's block index)
  regions.rs    ClayAmore/ER-Save-Editor src/db/regions.rs (Apache-2.0)
  bosses.rs     ClayAmore/ER-Save-Editor src/db/bosses.rs (Apache-2.0)
Grace areas come from db_er/graces.json.
"""

import collections
import json
import os
import re
import sys

R = sys.argv[1] + "/"
DB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "db_er", ""
)


def read(n):
    return open(R + n, encoding="utf-8").read()


def unesc(x):
    return x.replace("\\'", "'").replace('\\"', '"')


Z = [
    (int(a), unesc(c), d)
    for a, q, c, d in re.findall(
        r'\{\s*id:\s*(\d+),\s*name:\s*([\'"`])((?:\\.|(?!\2).)*)\2,\s*category:\s*\'(\w+)\'',
        read("zflags.ts"),
    )
]
bst = dict(tuple(map(int, row.split(","))) for row in read("bst.txt").split())
keep = (
    "ending",
    "ng",
    "greatRune",
    "mendingRune",
    "keyItems",
    "memoryStone",
    "talismanPouch",
    "acquiredMap",
    "crystalTear",
    "affinity",
    "ashOfWar",
    "crackedPot",
    "ritualPot",
    "perfumeBottle",
    "heftyCrackedPot",
    "cookbook",
    "grace",
    "boss",
    "sacredTear",
    "goldenSeed",
)
flags = {}
for i, n, c in Z:
    if c in keep and i // 1000 in bst:
        flags.setdefault(c, []).append([i, n])


# grace -> area, from the older name table (same published list, grouped)
def norm(n):
    return re.sub("[^a-z0-9]", "", n.lower())


area = {}
for a, v in json.load(open(DB + "graces.json", encoding="utf-8")).items():
    for _, n in v:
        area.setdefault(norm(n), re.sub(r",(?=\S)", "-", a))
flags["grace"] = [[i, n, area.get(norm(n), "Other")] for i, n in flags["grace"]]
regions = {
    int(i): n
    for i, n in re.findall(r'\(Region::\w+,\s*\((\d+),\s*"([^"]*)"', read("regions.rs"))
}
maps = dict(
    re.findall(
        r"id: 'm(\d\d_\d\d_\d\d_\d\d)', name: ['\"]((?:\\.|[^'\"\\]|'(?=[a-z]))*)['\"]",
        read("map-names.ts"),
    )
)
blocks = sorted({i // 1000 for v in flags.values() for i, *_ in v})
# bosses: ClayAmore's names carry the location where the other list repeats a name
loc = dict(
    (int(a), n)
    for a, n in re.findall(r'\(Boss::\w+,\s*\((\d+),\s*"([^"]*)"', read("bosses.rs"))
)
dup = {n for n, c in collections.Counter(n for _, n in flags["boss"]).items() if c > 1}
flags["boss"] = [[i, loc.get(i, n) if n in dup else n] for i, n in flags["boss"]]
seen = collections.Counter()
total = collections.Counter(n for _, n in flags["boss"])
for e in flags["boss"]:
    if total[e[1]] > 1:
        seen[e[1]] += 1
        e[1] = f"{e[1]} #{seen[e[1]]}"
for c, v in flags.items():
    for e in v:
        e[1] = (
            re.sub(
                r"^(Obtained|Acquired|Defeated|Unlock) (Map: |Ash of War: )?", "", e[1]
            ).replace("Affinity ", "")
            if c != "grace"
            else e[1]
        )
for c in ("goldenSeed", "sacredTear"):
    for e in flags[c]:
        e[1] = re.sub(r"^(Golden Seed|Sacred Tear): ?", "", e[1])
for e in flags["affinity"]:
    e[1] = re.sub(r"^\d+: ", "", e[1])
known = [e for e in flags["grace"] if e[2] != "Other"]
for e in flags["grace"]:
    if e[2] == "Other":
        e[2] = min(known, key=lambda k: abs(k[0] - e[0]))[2]
regions = {k: re.sub(r",(?=\S)", "-", n) for k, n in regions.items()}
out = {
    "_source": "See README.txt",
    "bst": {str(b): bst[b] for b in blocks},
    "flags": flags,
    "regions": {str(k): v for k, v in sorted(regions.items())},
    "maps": {k: unesc(v) for k, v in maps.items() if not k.endswith("_99")},
}
with open(DB + "progress.json", "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
print({k: len(v) for k, v in flags.items()}, len(regions), len(out["maps"]))
