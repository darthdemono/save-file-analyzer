"""db_bb/pickups.json: the item pickup flags (type 5, ids 50,000,000 to 59,999,999) from the game's own ItemLotParam,
each with the item names the lot holds. Run tools/params.py first (it writes ItemLotParam.json), then:
    python3 tools/gen_pickups.py <params json dir> db_bb
Chalice template areas (20, 29, 99) are left out: their flags are rebuilt for every dungeon run."""
import json
import sys
from collections import defaultdict
from pathlib import Path

CHALICE_AREAS = {20, 29, 99}
CAT = {0: "weapons", 1: "armor", 4: "goods"}


def main(src: Path, dest: Path):
    lots = json.loads((src / "ItemLotParam.json").read_text(encoding="utf-8"))
    names = json.loads((dest / "names.json").read_text(encoding="utf-8"))
    world = json.loads((dest / "world.json").read_text(encoding="utf-8"))["areas"]
    by_flag = defaultdict(set)
    for row in lots.values():
        f = row["getItemFlagId"]
        if not 50_000_000 <= f < 60_000_000:
            continue
        for i in range(1, 9):
            cat, iid = row[f"lotItemCategory{i:02d}"], row[f"lotItemId{i:02d}"]
            if cat in CAT and iid > 0:
                name = names[CAT[cat]].get(str(iid)) or f"{CAT[cat][:-1]} {iid}"
                n = row[f"lotItemNum{i:02d}"]
                by_flag[f].add(f"{name} x{n}" if n > 1 else name)
    areas = {}
    for f in sorted(by_flag):
        area, block = f // 100000 % 100, f // 10000 % 10
        if area in CHALICE_AREAS:
            continue
        key = f"{area}_{block}"
        a = areas.setdefault(key, {"label": world.get(key) or ("Elsewhere" if area == 0 else f"Map {key}"), "flags": {}})
        a["flags"][str(f)] = sorted(by_flag[f])
    out = {"source": "ItemLotParam from the user's own install (Bloodborne 1.09), getItemFlagId type 5", "areas": areas}
    (dest / "pickups.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(sum(len(a["flags"]) for a in areas.values()), "flags in", len(areas), "areas")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
