"""Item pickups found, from the event flag store. db_bb/pickups.json (tools/gen_pickups.py) lists every pickup flag of the
game's ItemLotParam with the items it holds, by map; a flag set in the save means that pickup was taken."""
import json
from functools import lru_cache
from pathlib import Path

from . import flags
from .layout import Layout

TABLE = Path(__file__).resolve().parent.parent / "db_bb" / "pickups.json"


@lru_cache(maxsize=1)
def table() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.exists() else {}


def read(data: bytes, lay: Layout, t: dict | None = None) -> dict | None:
    t = table() if t is None else t
    if not t:
        return None
    areas, found, total, unreadable = [], 0, 0, 0
    for key, a in t["areas"].items():
        got, missed, n = 0, [], 0
        for flag, items in a["flags"].items():
            state = flags.is_set(data, lay, int(flag))
            if state is None:
                unreadable += 1
                continue
            n += 1
            if state:
                got += 1
            else:
                missed.append(" or ".join(items))
        found, total = found + got, total + n
        areas.append({"area": key, "label": a["label"], "found": got, "total": n, "missed": missed})
    return {"found": found, "total": total, "unreadable": unreadable, "areas": areas}


def taken(a: dict | None, b: dict | None) -> list[str]:
    """Pickups the later save has that the earlier one did not: what was missed in a and no longer is in b (by area, as a multiset)."""
    if not a or not b:
        return []
    out = []
    before = {x["area"]: list(x["missed"]) for x in a["areas"]}
    for x in b["areas"]:
        left = list(x["missed"])
        for item in before.get(x["area"], []):
            if item in left:
                left.remove(item)
            else:
                out.append(item)
    return out
