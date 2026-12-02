"""Weapons carried, with attack and requirements from the game's EquipParamWeapon (db_bb/weapons.json, tools/gen_weapons.py).
A row id is the save's weapon id plus 100 per upgrade level; Uncanny and Lost variants are not looked up."""
import json
from functools import lru_cache
from pathlib import Path

TABLE = Path(__file__).resolve().parent.parent / "db_bb" / "weapons.json"


@lru_cache(maxsize=1)
def table() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8")) if TABLE.exists() else {}


def lines(s: dict, t: dict | None = None) -> list[str]:
    t = table() if t is None else t
    if not t:
        return []
    stats = s["character"]["stats"]
    seen, rows = set(), []
    for grp in (s["inventory"], s["storage"]):
        for g in grp["weapons"]:
            k = (g["id"], g["level"], g["imprint"])
            now = t.get(str(g["id"] + g["level"] * 100))
            if k in seen or g["imprint"] or not now or not now[0]:
                continue
            seen.add(k)
            top = t.get(str(g["id"] + 1000))
            ok = stats["strength"] >= now[1] and stats["skill"] >= now[2]
            rows.append((g["name"], g["level"], now, top[0] if top else None, ok))
    if not rows:
        return []
    rows.sort(key=lambda r: (-r[2][0], r[0]))
    out = ["", f"### Weapons carried ({len(rows)})", "", "| Weapon | Level | Physical attack | At +10 | Needs Str | Needs Skill | Usable |", "|---|---|---|---|---|---|---|"]
    out += [f"| {n} | +{lv} | {a[0]} | {top if top is not None else '-'} | {a[1]} | {a[2]} | {'yes' if ok else 'no'} |" for n, lv, a, top, ok in rows]
    out.append("")
    out.append("_Physical attack is the weapon's base value before attribute scaling and gems; scaling is not shown. Usable means your Strength and Skill meet the requirements._")
    return out
