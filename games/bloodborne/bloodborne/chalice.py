"""Chalice dungeon progress, read from the event flag store (flags.py).
The store keeps one block group per map in its table, and the six chalice instances (areas 41 to 46) sit after them at map indexes 17 to 22
(notes/event_flags in the engine reverse-engineering: "areas 41..46 (chalice instances) -> 17..22"). The instance is reused: the flags
belong to the dungeon loaded in that slot, and the game rebuilds them when another chalice is used.
The slot's record (its type 9 block) holds the dungeon's map at bit 96. For the ten fixed dungeons (maps m29_BB_90_00)
db_bb/chalice_fixed.json, generated from the game by tools/gen_chalice.py, names every treasure bit, and the layer boss of
layer n is dead when type 1 bit 1800 + n - 1 is set. A root chalice builds its layout at random, so its bits are only counted.
Type 9 groups are left out of the counts because they hold state that switches back off (checked against two real snapshots)."""
import json
from functools import lru_cache
from pathlib import Path

from . import flags, lanterns
from .layout import Layout

FIRST_INDEX = len(flags.MAPS)
TABLE = Path(__file__).resolve().parent.parent / "db_bb" / "chalice_dungeons.json"
SLOTS = 6
TYPES = (1, 5, 6, 7)
FIXED = TABLE.with_name("chalice_fixed.json")
RECORD_MAP = 12  # byte offset of the map id (big endian) in the slot record
BOSS_BIT = 1800
GLYPHS = TABLE.with_name("glyphs.json")
HEADSTONE = 88328  # first altar slot's 125-byte record, from the inventory start (BB.Chalices.Reborn SaveFileReader)
HEADSTONE_SIZE = 125


@lru_cache(maxsize=1)
def fixed() -> dict:
    return json.loads(FIXED.read_text(encoding="utf-8"))["maps"] if FIXED.exists() else {}


@lru_cache(maxsize=1)
def glyphs() -> dict:
    return json.loads(GLYPHS.read_text(encoding="utf-8")) if GLYPHS.exists() else {}


@lru_cache(maxsize=1)
def lineups() -> dict:
    """glyph -> boss names in layer order (db_bb/glyph_bosses.json, from the community catalogue)."""
    p = GLYPHS.with_name("glyph_bosses.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _layer_dead(data: bytes, lay: Layout, slot: int) -> list[int]:
    """Layers 1 to 4 whose boss flag (type 1, bit 1800 + layer - 1) is set in the slot's loaded dungeon."""
    return [n for n in range(1, 5) if _bit(data, lay, slot, 1, BOSS_BIT + n - 1)]


def kills(c: dict | None) -> list[dict]:
    """Layer bosses one snapshot's slots show as defeated: [{label, layer, boss}] (boss None when the lineup is unknown)."""
    out = []
    for s in (c or {}).get("slots", []):
        d = s.get("dungeon")
        if d:
            out += [{"label": d["chalice"] + " (fixed)", "layer": b["layer"], "boss": b["boss"]} for b in d["bosses"] if b["defeated"]]
            continue
        names = s.get("lineup") or []
        label = ("glyph " + s["glyph"]) if s.get("glyph") else "unnamed dungeon " + s["map"]
        out += [{"label": label, "layer": n, "boss": names[n - 1] if n <= len(names) else None} for n in s.get("layerDead", [])]
    return out


def _record(data: bytes, lay: Layout, slot: int, table: dict) -> tuple[str, str | None]:
    """(the altar record's seed bytes 12 to 19 as hex, the glyph for them when db_bb/glyphs.json knows it)."""
    at = lay.inventory + HEADSTONE + slot * HEADSTONE_SIZE
    key = data[at + 12:at + 20].hex()
    return key, table.get(key)


def _block(lay: Layout, slot: int, t: int, zone: int) -> int:
    key = zone * 115 + 50 + 23 * flags.MAP_TYPES.index(t) + FIRST_INDEX + slot
    return lay.aob + flags.POOL_AFTER_AOB + key * flags.BLOCK


def _bit(data: bytes, lay: Layout, slot: int, t: int, flag: int) -> bool:
    return bool(data[_block(lay, slot, t, flag // 1000) + (flag % 1000 >> 3)] & (0x80 >> (flag % 1000 & 7)))


def _dungeon(data: bytes, lay: Layout, slot: int, table: dict) -> tuple[str, dict | None]:
    """(the loaded map as hex, what the slot says about it when it is one of the fixed dungeons)."""
    at = _block(lay, slot, 9, 0) + RECORD_MAP
    key = data[at:at + 4].hex()
    d = table.get(key)
    if not d:
        return key, None
    taken, left = [], []
    for t in d["treasures"]:
        got = _bit(data, lay, slot, 5, t["flag"]) if t["slot"] else bool(flags.is_set(data, lay, t["flag"]))
        (taken if got else left).append({"layer": t["layer"], "items": t["items"]})
    bosses = [{"layer": n, "boss": name, "defeated": _bit(data, lay, slot, 1, BOSS_BIT + n - 1)} for n, name in enumerate(d["bosses"], 1)]
    return key, {"chalice": d["chalice"], "bosses": bosses, "taken": taken, "left": left}


def _layers(data: bytes, lay: Layout, slot: int, lamps: list[dict]) -> list[str]:
    """Names of the dungeon's own lamps (Chamber of the Seal, Layer One ... Layer Four: Heart) lit in one slot.
    Their template flags are 7290020n (map 29); the loaded instance keeps the same zone and bit in its own type 7 block."""
    key = 50 + 23 * flags.MAP_TYPES.index(7) + FIRST_INDEX + slot
    at = lay.aob + flags.POOL_AFTER_AOB + key * flags.BLOCK
    return [x["name"] for x in lamps if x["flag"] // 1000 == 72900 and data[at + (x["flag"] % 1000 >> 3)] & (0x80 >> (x["flag"] % 1000 & 7))]


def read(data: bytes, lay: Layout, lamps: list[dict] | None = None, table: dict | None = None, glyph_table: dict | None = None) -> dict:
    lamps = lanterns.table() if lamps is None else lamps
    table = fixed() if table is None else table
    glyph_table = glyphs() if glyph_table is None else glyph_table
    slots = []
    for i in range(SLOTS):
        counts = {}
        for t in TYPES:
            n = 0
            for z in range(10):
                key = z * 115 + 50 + 23 * flags.MAP_TYPES.index(t) + FIRST_INDEX + i
                at = lay.aob + flags.POOL_AFTER_AOB + key * flags.BLOCK
                n += sum(bin(b).count("1") for b in data[at:at + flags.BLOCK])
            counts[f"type{t}"] = n
        total = sum(counts.values())
        if total:
            key, dungeon = _dungeon(data, lay, i, table)
            seed, glyph = _record(data, lay, i, glyph_table)
            slots.append({"area": 41 + i, "flagsSet": total, "byType": counts, "layers": _layers(data, lay, i, lamps), "map": key, "dungeon": dungeon, "seed": seed, "glyph": glyph,
                          "layerDead": _layer_dead(data, lay, i), "lineup": lineups().get(glyph) if glyph else None})
    return {"slots": slots, "flagsSet": sum(s["flagsSet"] for s in slots)}


@lru_cache(maxsize=1)
def dungeons() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))["dungeons"] if TABLE.exists() else {}


def guide(held: list[str], table: dict | None = None, skip: set[str] = frozenset()) -> list[str]:
    """Layer bosses and loot of the fixed dungeons the held chalices open (Fandom wiki data, db_bb/chalice_dungeons.json)."""
    table = dungeons() if table is None else table
    out = []
    for name, d in table.items():
        mine = [c for c in d["chalices"] if c in held]
        if not mine or skip & set(d["chalices"]):
            continue
        out += ["", f"#### {name} (opened by {', '.join(mine)})", ""]
        boss = {b["layer"]: b["boss"] for b in d["bosses"]}
        for layer in sorted(set(boss) | {int(k) for k in d["loot"]}):
            loot = d["loot"].get(str(layer), [])
            out.append(f"- **Layer {layer}:** boss {boss.get(layer, 'unknown')}." + (f" Loot: {', '.join(loot)}." if loot else ""))
    return out


def delta(a: dict | None, b: dict | None) -> int:
    """Chalice flags a later snapshot set that the earlier one did not have (negative when a different chalice was loaded)."""
    return (b or {}).get("flagsSet", 0) - (a or {}).get("flagsSet", 0)


def _grouped(treasures: list[dict]) -> list[str]:
    """One line per layer: "Molotov Cocktail x2, Ritual Blood (3) (2 chests)"."""
    out = []
    for layer in sorted({t["layer"] for t in treasures}):
        names = [t["items"] for t in treasures if t["layer"] == layer]
        out.append(f"  - {'Layer ' + str(layer) if layer else 'Layer not known'}: " + ", ".join(
            n + (f" ({names.count(n)} places)" if names.count(n) > 1 else "") for n in dict.fromkeys(names)))
    return out


def lines(slot: dict) -> list[str]:
    """The resolved part of one slot: bosses and treasures by name."""
    d = slot.get("dungeon")
    glyph = [f"- **Glyph in slot m{slot['area']}:** {slot['glyph']} (altar record {slot['seed']})"] if slot.get("glyph") else []
    if not d:
        dead, names = slot.get("layerDead") or [], slot.get("lineup") or []
        head = [f"- **Dungeon in slot m{slot['area']}:** map {slot['map']}, not one of the fixed dungeons (a root chalice builds a random layout), so its treasures are counted only."]
        if names:
            head.append("- **Layer bosses in the glyph's lineup:** " + ", ".join(f"{n} {b}" + (" (defeated)" if n in dead else " (alive)") for n, b in enumerate(names, 1)))
        elif dead:
            head.append("- **Layer boss flags set in this dungeon:** layers " + ", ".join(map(str, dead)) + " (the glyph's boss names are not in the catalogue)")
        return head + glyph
    total = len(d["taken"]) + len(d["left"])
    out = [f"- **Dungeon in slot m{slot['area']}:** {d['chalice']} (fixed layout)",
           "- **Layer bosses:** " + ", ".join(f"{b['layer']} {b['boss']} ({'defeated' if b['defeated'] else 'alive'})" for b in d["bosses"]),
           f"- **Treasures taken:** {len(d['taken'])} of {total}"]
    if d["left"]:
        out += ["- **Still there:**"] + _grouped(d["left"])
    if d["taken"]:
        out += ["- **Taken:**"] + _grouped(d["taken"])
    return out + glyph


def taken(a: dict | None, b: dict | None) -> list[str]:
    """Fixed dungeon treasures the later save took that the earlier one had not (all of them after a different dungeon was loaded)."""
    before = {s["area"]: s for s in (a or {}).get("slots", [])}
    out = []
    for s in (b or {}).get("slots", []):
        if not s.get("dungeon"):
            continue
        old = before.get(s["area"], {})
        had = [t["items"] for t in (old.get("dungeon") or {}).get("taken", [])] if old.get("map") == s["map"] else []
        for t in s["dungeon"]["taken"]:
            if t["items"] in had:
                had.remove(t["items"])
            else:
                out.append(t["items"])
    return out
