"""Chalice dungeon progress, read from the event flag store (flags.py).
The store keeps one block group per map in its table, and the six chalice instances (areas 41 to 46) sit after them at map indexes 17 to 22
(notes/event_flags in the engine reverse-engineering: "areas 41..46 (chalice instances) -> 17..22"). The instance is reused: the flags
belong to the dungeon loaded in that slot, and the game rebuilds them when another chalice is used. The engine's own tables do not name
chalice flags ("out of scope"), so this counts flags set per type instead of naming steps. Type 9 groups are left out because they hold
state that switches back off (checked against two real snapshots)."""
import json
from functools import lru_cache
from pathlib import Path

from . import flags, lanterns
from .layout import Layout

FIRST_INDEX = len(flags.MAPS)
TABLE = Path(__file__).resolve().parent.parent / "db_bb" / "chalice_dungeons.json"
SLOTS = 6
TYPES = (1, 5, 6, 7)


def _layers(data: bytes, lay: Layout, slot: int, lamps: list[dict]) -> list[str]:
    """Names of the dungeon's own lamps (Chamber of the Seal, Layer One ... Layer Four: Heart) lit in one slot.
    Their template flags are 7290020n (map 29); the loaded instance keeps the same zone and bit in its own type 7 block."""
    key = 50 + 23 * flags.MAP_TYPES.index(7) + FIRST_INDEX + slot
    at = lay.aob + flags.POOL_AFTER_AOB + key * flags.BLOCK
    return [x["name"] for x in lamps if x["flag"] // 1000 == 72900 and data[at + (x["flag"] % 1000 >> 3)] & (0x80 >> (x["flag"] % 1000 & 7))]


def read(data: bytes, lay: Layout, lamps: list[dict] | None = None) -> dict:
    lamps = lanterns.table() if lamps is None else lamps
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
            slots.append({"area": 41 + i, "flagsSet": total, "byType": counts, "layers": _layers(data, lay, i, lamps)})
    return {"slots": slots, "flagsSet": sum(s["flagsSet"] for s in slots)}


@lru_cache(maxsize=1)
def dungeons() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))["dungeons"] if TABLE.exists() else {}


def guide(held: list[str], table: dict | None = None) -> list[str]:
    """Layer bosses and loot of the fixed dungeons the held chalices open (Fandom wiki data, db_bb/chalice_dungeons.json)."""
    table = dungeons() if table is None else table
    out = []
    for name, d in table.items():
        mine = [c for c in d["chalices"] if c in held]
        if not mine:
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
