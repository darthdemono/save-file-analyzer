"""db_bb/chalice_fixed.json: every treasure of the ten fixed Chalice Dungeons, from the user's own install, with the
event flag each one sets in the altar slot. Run tools/params.py first (ItemLotParam, HolygrailExParam), then:
    python3 tools/gen_chalice.py <dvdroot_ps4> <params json dir> db_bb

A fixed dungeon has its own map m29_BB_90_00. A treasure lot's getItemFlagId is only the base of its group: the dungeon
numbers the treasures of one group from that base in the order of their event ids in the map (checked against two full
runs on the author's saves: every set bit named, and the item amounts match the inventory differences).
The hundreds digit of the lot id is the layer, counted from 0; lots of a layer the dungeon does not have are dropped."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gamefiles  # noqa: E402

CAT = {0: "weapons", 1: "armor", 4: "goods"}
GEM = 8


def items(row: dict, names: dict) -> str:
    out = []
    for i in range(1, 9):
        cat, iid, n = row[f"lotItemCategory{i:02d}"], row[f"lotItemId{i:02d}"], row[f"lotItemNum{i:02d}"]
        if iid <= 0:
            continue
        name = "Blood gem (rolled by the game)" if cat == GEM else names.get(CAT.get(cat, ""), {}).get(str(iid), f"item {iid}")
        out.append(f"{name} x{n}" if n > 1 else name)
    return " or ".join(out)


def treasures(found: list, lots: dict, names: dict, layers: int) -> list[dict]:
    """[{layer, flag, slot, items}]: `slot` is true when the flag is a bit of the altar slot's own item group."""
    seen, out = Counter(), []
    for _, lot in found:
        row = lots.get(str(lot))
        if not row:
            continue
        base = row["getItemFlagId"]
        if base // 10_000_000 == 5 and base // 100_000 % 100 == 29:
            flag, layer = base + seen[base], lot % 1000 // 100 + 1
            seen[base] += 1
            if layer <= layers:
                out.append({"layer": layer, "flag": flag % 10_000, "slot": True, "items": items(row, names)})
        elif base > 0:
            out.append({"layer": 0, "flag": base, "slot": False, "items": items(row, names)})
    return sorted(out, key=lambda t: (t["layer"], t["items"], t["flag"]))


def main(dvd: Path, params: Path, dest: Path):
    lots = json.loads((params / "ItemLotParam.json").read_text(encoding="utf-8"))
    grails = json.loads((params / "HolygrailExParam.json").read_text(encoding="utf-8"))
    names = json.loads((dest / "names.json").read_text(encoding="utf-8"))
    wiki = json.loads((dest / "chalice_dungeons.json").read_text(encoding="utf-8"))["dungeons"]
    maps = {}
    for gid, g in grails.items():
        base = g["mapBaseId"]
        if g["isGenericHolygrail"] or base % 10 != 9:
            continue
        area = base // 10
        path = dvd / f"map/mapstudio/m29_{area:02d}_90_00/m29_{area:02d}_90_00.msb.dcx"
        name = names["goods"].get(gid)
        guide = next((d for d in wiki.values() if name in d["chalices"]), None)
        if not path.exists() or not name or not guide:
            continue
        bosses = [b["boss"] for b in sorted(guide["bosses"], key=lambda b: b["layer"])]
        found = treasures(gamefiles.msb_treasures(path.read_bytes()), lots, names, len(bosses))
        for t in found:
            if not t["layer"]:  # a global flag carries no layer: take it from the wiki's layer lists
                t["layer"] = next((int(k) for k, v in guide["loot"].items() if any(e.startswith(t["items"]) for e in v)), 0)
        found.sort(key=lambda t: (t["layer"], t["items"], t["flag"]))
        maps[f"{0x1d << 24 | area << 16 | 90 << 8:08x}"] = {"chalice": name, "bosses": bosses, "treasures": found}
    out = {"source": "m29_BB_90_00 maps and ItemLotParam from the user's own install (Bloodborne 1.09); boss names from chalice_dungeons.json", "maps": dict(sorted(maps.items()))}
    (dest / "chalice_fixed.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for m in out["maps"].values():
        print(m["chalice"], len(m["bosses"]), "layers", len(m["treasures"]), "treasures")


if __name__ == "__main__":
    main(*(Path(a) for a in sys.argv[1:4]))
