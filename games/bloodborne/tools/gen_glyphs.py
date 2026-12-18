"""db_bb/glyphs.json: chalice glyph by the dungeon's seed record, for the glyph line of the Chalice dungeons section.
The save never stores the glyph text; an altar slot keeps the dungeon's 125-byte record (inventory + 88328 + 125 * (slot - 1)), and
bytes 12 to 19 of it (map id again, then the two config bytes) are what tell one dungeon from another. The glyph is the community's
name for that record, so it comes from a public list: LL4nc33/BB.Chalices.Reborn catalogue.json (glyph + record bytes). CONFIRMED holds
glyphs the owner stated himself and checked against his own altar slot.
    python3 tools/gen_glyphs.py <catalogue.json> db_bb
"""
import json
import sys
from pathlib import Path

CONFIRMED = {"1d32155800001a99": "cummmfpk"}  # owner, 15-12-2026: the loaded root dungeon in altar slot 1


def main(cat_path: str, out_dir: str) -> None:
    cat = json.loads(Path(cat_path).read_text(encoding="utf-8"))
    table = {}
    for entries in cat.values():
        for e in entries:
            b = e.get("bytes")
            if b and len(b) >= 20 and len(e.get("glyph", "")) == 8:
                table.setdefault("".join(b[12:20]).lower(), e["glyph"])
    table.update(CONFIRMED)
    Path(out_dir, "glyphs.json").write_text(json.dumps(dict(sorted(table.items())), separators=(",", ":")) + "\n", encoding="utf-8")
    print(len(table), "glyphs")
    lineups = {}  # glyph -> boss names in layer order, from the catalogue description before " -- "
    for entries in cat.values():
        for e in entries:
            names = [x.strip() for x in e.get("desc", "").split(" -- ")[0].split(" | ") if x.strip()]
            if e.get("glyph") and names:
                lineups[e["glyph"]] = names
    Path(out_dir, "glyph_bosses.json").write_text(json.dumps(dict(sorted(lineups.items())), separators=(",", ":")) + "\n", encoding="utf-8")
    print(len(lineups), "boss lineups")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
