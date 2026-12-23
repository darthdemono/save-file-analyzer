"""Player data for the Minecraft reader: inventory, effects, statistics and advancements."""
import json

from lib import nbt

MODES = ("Survival", "Creative", "Adventure", "Spectator")


def load_nbt(path):
    with open(path, "rb") as fh:
        return nbt.load(fh.read())


def load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def short(i):
    return str(i).removeprefix("minecraft:")


def _text(v):
    """A custom name: plain string, JSON text component or NBT compound."""
    if isinstance(v, str):
        if v[:1] in '{["':
            try:
                return _text(json.loads(v))
            except ValueError:
                return v
        return v
    if isinstance(v, dict):
        return _text(v.get("text") or v.get("translate") or "") + "".join(_text(x) for x in v.get("extra", []))
    if isinstance(v, list):
        return "".join(_text(x) for x in v)
    return "" if v is None else str(v)


def _item(tag, where, slot):
    comps, old = tag.get("components", {}), tag.get("tag", {})
    ench = comps.get("minecraft:enchantments") or comps.get("minecraft:stored_enchantments") or {}
    notes = [f"{short(k)} {v}" for k, v in ench.get("levels", ench).items()]
    notes += [f"{short(e.get('id'))} {e.get('lvl')}" for e in old.get("Enchantments", old.get("StoredEnchantments", [])) if isinstance(e, dict)]
    custom = _text(comps.get("minecraft:custom_name", old.get("display", {}).get("Name")))
    if custom:
        notes.insert(0, f'named "{custom}"')
    damage = comps.get("minecraft:damage", old.get("Damage"))
    if damage:
        notes.append(f"damage {damage}")
    inside = comps.get("minecraft:container") or old.get("BlockEntityTag", {}).get("Items") or comps.get("minecraft:bundle_contents") or []
    if inside:
        held = [x.get("item", x) for x in inside]
        notes.append("contains " + ", ".join(f"{short(x.get('id'))} x{x.get('count', x.get('Count', 1))}" for x in held))
    return (where, slot, short(tag.get("id")), tag.get("count", tag.get("Count", 1)), "; ".join(notes))


def _inventory(p):
    out = []
    for tag in p.get("Inventory", []):
        s = tag.get("Slot", 0)
        where = "Hotbar" if 0 <= s <= 8 else "Armour" if 100 <= s <= 103 else "Offhand" if s == -106 else "Inventory"
        out.append(_item(tag, where, s))
    for slot, tag in p.get("equipment", {}).items():
        out.append(_item(tag, "Offhand" if slot == "offhand" else "Armour", slot))
    out += [_item(t, "Ender chest", t.get("Slot", 0)) for t in p.get("EnderItems", [])]
    for key in ("cardinal_components", "fabric:attachments", "neoforge:attachments", "ForgeCaps"):
        stack = list(p.get(key, {}).items())
        while stack:
            label, v = stack.pop()
            if isinstance(v, dict):
                if "id" in v and ("count" in v or "Count" in v):
                    out.append(_item(v, f"Mod slots: {label.split('.')[0]}", v.get("Slot", "")))
                else:
                    stack += [(label if k.isdigit() else f"{label}.{k}", x) for k, x in v.items()]
            elif isinstance(v, list):
                stack += [(label, x) for x in v if isinstance(x, (dict, list))]
    return out


def _pos(v):
    return ", ".join(str(int(x)) for x in v) if v else None


def player(tag, uuid, names):
    respawn = tag.get("respawn") or {}
    if "SpawnX" in tag:
        respawn = dict(pos=[tag["SpawnX"], tag["SpawnY"], tag["SpawnZ"]], dimension=tag.get("SpawnDimension"))
    death = tag.get("LastDeathLocation") or {}
    out = dict(uuid=uuid, name=names.get(uuid, uuid), position=_pos(tag.get("Pos")), dimension=short(tag.get("Dimension", "")),
               mode=MODES[tag.get("playerGameType", 0) % 4], health=round(tag.get("Health", 0), 1), food=tag.get("foodLevel"),
               saturation=round(tag.get("foodSaturationLevel", 0), 1), xpLevel=tag.get("XpLevel", 0), xpTotal=tag.get("XpTotal", 0),
               score=tag.get("Score", 0), recipes=len(tag.get("recipeBook", {}).get("recipes", [])), seenCredits=bool(tag.get("seenCredits")))
    out["respawn"] = f"{_pos(respawn.get('pos'))} in {short(respawn.get('dimension') or 'overworld')}" if respawn.get("pos") else None
    out["lastDeath"] = f"{_pos(death.get('pos'))} in {short(death.get('dimension'))}" if death else None
    out["effects"] = [(short(e.get("id", e.get("Id"))), e.get("amplifier", e.get("Amplifier", 0)) + 1, e.get("duration", e.get("Duration", 0)) // 20)
                      for e in tag.get("active_effects") or tag.get("ActiveEffects") or []]
    out["attributes"] = [(short(a.get("id", a.get("Name"))), a.get("base", a.get("Base"))) for a in tag.get("attributes", tag.get("Attributes", []))]
    out["items"] = _inventory(tag)
    return out


def stats(path):
    return {short(c): {short(k): v for k, v in values.items()} for c, values in load_json(path).get("stats", {}).items()}


def advancements(path):
    done = []
    for key, v in load_json(path).items():
        if isinstance(v, dict) and v.get("done") and "recipes/" not in key:
            stamp = max((d for d in v.get("criteria", {}).values() if isinstance(d, str)), default="")[:19]
            shown = f"{stamp[8:10]}-{stamp[5:7]}-{stamp[:4]} {stamp[11:16]}" if stamp else ""
            done.append((stamp, short(key), shown))
    return [(k, d) for _, k, d in sorted(done)]
