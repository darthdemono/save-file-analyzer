"""Subnautica (2018): a save slot folder with gameinfo.json, scene-objects.bin (the diver, story, escape pod) and
global-objects.bin (bases, vehicles, containers). The .bin files are protobuf-net records, each with its length in
front: object header, component count, then a name and a message per component. Field numbers follow the game's
ProtoMember attributes. Names come from db/subnautica.json (tools/subnautica_names.py)."""
import glob, json, re, struct
from collections import Counter
from pathlib import Path

from lib.common import SaveError, blob, bullets, duration, mtime, table

NAME = "Subnautica"
SUFFIXES = ("gameinfo.json",)
_LOW = "AppData/LocalLow/Unknown Worlds/Subnautica/Subnautica/SavedGames"
_APP = "Subnautica/SNAppData/SavedGames"
ROOTS = (f"~/Games/SteamLibrary/steamapps/common/{_APP}", f"~/.steam/steam/steamapps/common/{_APP}", f"~/Games/{_APP}",
         f"~/Games/Heroic/{_APP}", f"~/Games/Heroic/Prefixes/Subnautica/drive_c/users/*/{_LOW}", f"/mnt/*/Backup/{_LOW}",
         f"/mnt/*/Backup/{_APP}", f"/mnt/*/{_LOW}")
DB = Path(__file__).resolve().parents[1] / "db" / "subnautica.json"
DAY = 1200  # seconds of world clock in one in-game day
MODES = {0: "Survival", 2: "Freedom", 257: "Hardcore", 1790: "Creative"}  # GameModeOption
CELLS = {1: "Rooms", 2: "Foundations", 4: "Corridor pieces", 5: "Observatories", 6: "Connectors", 7: "Moonpools",
         8: "Scanner rooms", 9: "Scanner rooms"}  # Base.CellType; 3 is "taken by a neighbouring piece"
CONTAINERS = ("StorageContainer", "SeamothStorageContainer")
VEHICLES = {"SeaMoth": "Seamoth", "Exosuit": "Prawn suit", "SubRoot": "Cyclops"}


def varint(data, p):
    value = shift = 0
    while True:
        if p >= len(data) or shift > 63:
            raise SaveError("cut off inside a number")
        byte = data[p]
        p += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, p
        shift += 7


def chunk(data, p):
    size, p = varint(data, p)
    if p + size > len(data):
        raise SaveError("record passes the end of the file")
    return data[p : p + size], p + size


def message(data):
    """{field number: [values]}; bytes for nested messages and text, floats and ints otherwise."""
    out, p = {}, 0
    while p < len(data):
        key, p = varint(data, p)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, p = varint(data, p)
        elif wire == 2:
            value, p = chunk(data, p)
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            if p + size > len(data):
                raise SaveError("record passes the end of the file")
            value, p = struct.unpack_from("<d" if wire == 1 else "<f", data, p)[0], p + size
        else:
            raise SaveError(f"unknown record type {wire}")
        out.setdefault(field, []).append(value)
    return out


def one(fields, number, default=0):
    return fields.get(number, [default])[0]


def text(fields, number):
    return one(fields, number, b"").decode("utf-8", "replace")


def sub(fields, number):
    return message(one(fields, number, b""))


def stream(data):
    """Every object in a serialized stream: {id, class, parent, parts: {component name: message bytes}}."""
    p, out = 0, []
    while p < len(data):
        record, p = chunk(data, p)
        try:
            head = message(record)
        except SaveError:
            continue
        if 4 not in head or 6 not in head:  # stream and loop headers carry neither tag nor id
            continue
        record, p = chunk(data, p)
        parts = {}
        for _ in range(one(message(record), 1)):
            name, p = chunk(data, p)
            body, p = chunk(data, p)
            parts[text(message(name), 1).rsplit(".", 1)[-1]] = body
        out.append({"id": text(head, 6), "class": text(head, 7), "parent": text(head, 8), "parts": parts})
    return out


def scene(data):
    """scene-objects.bin: {scene object name: its objects}."""
    record, _ = chunk(data, 0)
    out = {}
    for entry in message(record).get(2, []):
        entry = message(entry)
        out[text(entry, 1)] = stream(one(sub(entry, 2), 3, b""))
    return out


def position(obj):
    """(x, y, z) of an object's Transform."""
    if "Transform" not in obj["parts"]:
        return None
    p = sub(message(obj["parts"]["Transform"]), 1)
    return tuple(one(p, i, 0.0) for i in (1, 2, 3))


def turn(q, v):
    """Vector v turned by the quaternion q (x, y, z, w)."""
    x, y, z, w = q
    t = (2 * (y * v[2] - z * v[1]), 2 * (z * v[0] - x * v[2]), 2 * (x * v[1] - y * v[0]))
    return (v[0] + w * t[0] + y * t[2] - z * t[1], v[1] + w * t[1] + z * t[0] - x * t[2], v[2] + w * t[2] + x * t[1] - y * t[0])


def depth(obj, by_id=None):
    """Metres below the surface. A child's Transform is local, so it is carried up through its parents."""
    p = position(obj)
    if not p:
        return None
    for up in ancestors(obj, by_id or {}):
        if "Transform" not in up["parts"]:
            continue
        f = message(up["parts"]["Transform"])
        at, rotation, scale = sub(f, 1), sub(f, 2), sub(f, 3)
        p = turn([one(rotation, i, 0.0) for i in (1, 2, 3, 4)], [p[i] * one(scale, i + 1, 0.0) for i in range(3)])
        p = [p[i] + one(at, i + 1, 0.0) for i in range(3)]
    return round(max(0.0, -p[1]))


def component(obj, name):
    return message(obj["parts"].get(name, b""))


def battery(obj):
    f = component(obj, "Battery")
    return (one(f, 2, 0.0), one(f, 3, 0.0)) if "Battery" in obj["parts"] else None


def names():
    return json.loads(DB.read_text(encoding="utf-8")) if DB.is_file() else {}


def words(key):
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", key.replace("_", " "))


def tech(db, number):
    return db.get("tech", {}).get(str(number), f"tech {number}")


def thing(db, obj):
    return db.get("classes", {}).get(obj["class"], f"unnamed object {obj['class'][:8]}")


def ancestors(obj, by_id):
    seen = set()
    while obj["parent"] in by_id and obj["parent"] not in seen:
        seen.add(obj["parent"])
        obj = by_id[obj["parent"]]
        yield obj


def holder(obj, by_id):
    """The container an item is stored in, "" when it lies loose, None when it is a part of another item."""
    for up in ancestors(obj, by_id):
        if any(c in up["parts"] for c in CONTAINERS):
            return up["id"]
        if "Pickupable" in up["parts"]:
            return None
    return ""


def carried(inventory):
    """(bag items, {slot: item}, quick slots) from the Inventory component."""
    bag = stream(one(inventory, 2, b""))
    root = bag[0]["id"] if bag and not bag[0]["class"] else None
    by_id = {o["id"]: o for o in bag}
    items = [dict(o, charge=next((battery(x) for x in bag if battery(x) and any(u is o for u in ancestors(x, by_id))), None))
             for o in bag if o["parent"] == root and root]
    gear = {o["id"]: o for o in stream(one(inventory, 4, b""))}
    slots = {}
    for entry in inventory.get(5, []):
        entry = message(entry)
        if text(entry, 2) in gear:
            slots[text(entry, 1)] = gear[text(entry, 2)]
    every = {o["id"]: o for o in items + list(gear.values())}
    quick = [every.get(v.decode("utf-8", "replace")) for v in inventory.get(3, [])]
    return items, slots, quick


def vehicle(kind, obj, by_id, db):
    body = component(obj, kind)
    if kind != "SubRoot":
        body = sub(body, 2000)
    modules = []
    slots = [] if kind == "SubRoot" else body.get(5, [])  # the Cyclops keeps its modules in an upgrade console
    for o in by_id.values():
        if "UpgradeConsole" in o["parts"] and any(u is obj for u in ancestors(o, by_id)):
            slots = slots + sub(component(o, "UpgradeConsole"), 1300).get(3, [])
    for slot in slots:
        fitted = by_id.get(text(message(slot), 2))
        if fitted:
            modules.append(thing(db, fitted))
    cells = [battery(o) for o in by_id.values() if battery(o) and any(u is obj for u in ancestors(o, by_id))]
    live = component(obj, "LiveMixin")
    return {"kind": VEHICLES[kind], "name": text(body, 2), "id": obj["id"], "depth": depth(obj, by_id), "health": one(live, 1, None) if live else None,
            "energy": sum(c for c, _ in cells), "capacity": sum(c for _, c in cells), "modules": sorted(modules)}


def world(objects, db):
    """Containers, loose items, vehicles, bases, built pieces and beacons of one object list."""
    by_id = {o["id"]: o for o in objects}
    stored, loose, built, vehicles, bases, beacons = {}, Counter(), Counter(), [], [], []
    for o in objects:
        parts = o["parts"]
        if "Pickupable" in parts:
            where = holder(o, by_id)
            if where:
                stored.setdefault(where, Counter())[thing(db, o)] += 1
            elif where == "":
                loose[thing(db, o)] += 1
        if "Constructable" in parts:
            c = sub(component(o, "Constructable"), 3000)
            built[(tech(db, one(c, 6)), one(c, 5, 0.0) >= 1)] += 1
        for kind in VEHICLES:
            if kind in parts and (kind != "SubRoot" or "CyclopsMotorMode" in parts):
                vehicles.append(vehicle(kind, o, by_id, db))
        if "Base" in parts:
            cells = component(o, "Base").get(3, [])
            bases.append({"id": o["id"], "depth": depth(o, by_id), "cells": Counter(CELLS.get(c, f"Cell type {c}") for c in cells if c not in (0, 3))})
        if "Beacon" in parts:
            beacons.append((text(component(o, "Beacon"), 2), depth(o, by_id)))
    bases = [b for b in bases if b["cells"]]
    places = {b["id"]: f"Base {i + 1}" for i, b in enumerate(bases)}
    places.update({v["id"]: f"{v['kind']} {v['name']}".strip() for v in vehicles})
    containers = []
    for key, items in stored.items():
        box = by_id[key]
        where = next((places[up["id"]] for up in [box, *ancestors(box, by_id)] if up["id"] in places), "")
        containers.append((thing(db, box), where, depth(box, by_id), dict(items)))
    built = [(name, done, count) for (name, done), count in sorted(built.items())]
    return {"containers": containers, "loose": dict(loose), "built": built, "vehicles": vehicles, "bases": bases, "beacons": beacons}


def timed(fields, number):
    """[(key, world clock)] of a dictionary field, oldest first."""
    out = []
    for entry in fields.get(number, []):
        entry = message(entry)
        out.append((text(entry, 1), one(sub(entry, 2), 1, 0.0)))
    return sorted(out, key=lambda e: (e[1], e[0]))


def header(path):
    info = json.loads(blob(str(path)).decode("utf-8-sig"))
    if not isinstance(info, dict) or "gameTime" not in info:
        raise SaveError("not a Subnautica slot header")
    return {k: v for k, v in info.items() if k not in ("userName", "machineName", "session")}  # who and which computer


def find(roots):
    """Slot headers, oldest first. Not lib.common.find: it takes two gameinfo.json of one size and second for one file."""
    seen = {}
    for pattern in roots:
        for root in glob.glob(str(Path(pattern).expanduser())):
            root = Path(root)
            for f in [root] if root.is_file() else root.rglob("gameinfo.json"):
                if f.name == "gameinfo.json":
                    seen.setdefault(f.read_bytes(), str(f))  # the header carries the save time in ticks
    return sorted(seen.values(), key=mtime)


def FOLDER_SAVE(path):
    return (Path(path) / "gameinfo.json").is_file()


def read(path):
    path = Path(path)
    slot = path if path.is_dir() else path.parent
    try:
        info = header(slot / "gameinfo.json")
        entities = scene((slot / "scene-objects.bin").read_bytes())
        shared = stream((slot / "global-objects.bin").read_bytes())
    except (ValueError, FileNotFoundError, TypeError, AttributeError) as e:  # damaged or missing files
        raise SaveError(f"not a readable Subnautica slot: {e}")
    db = names()
    diver = next((o for o in entities.get("Player", []) if "Player" in o["parts"]), None)
    if not diver:
        raise SaveError("no player in scene-objects.bin")
    every = [o for objects in entities.values() for o in objects]
    player, survival = component(diver, "Player"), component(diver, "Survival")
    goals = next((component(o, "StoryGoalManager") for o in every if "StoryGoalManager" in o["parts"]), {})
    clock = next((one(component(o, "DayNightCycle"), 3, 0.0) for o in every if "DayNightCycle" in o["parts"]), 0.0)
    scanner = sub(player, 9)
    bag, slots, quick = carried(component(diver, "Inventory"))
    return {
        "slot": slot.name, "info": info, "clock": clock, "depth": depth(diver),
        "vitals": {"Health": one(component(diver, "LiveMixin"), 1, 0.0), "Food": one(survival, 2, 0.0),
                   "Water": one(survival, 3, 0.0), "Oxygen in lungs": one(component(diver, "Oxygen"), 1, 0.0)},
        "sick": bool(one(player, 14)),
        "bag": [(thing(db, o), o["charge"]) for o in bag],
        "equipment": {slot: thing(db, o) for slot, o in slots.items()},
        "quick": [thing(db, o) if o else "" for o in quick],
        "known": player.get(5, []), "used": player.get(11, []), "analyzed": player.get(13, []),
        "scanned": scanner.get(4, []),
        "fragments": [(one(e, 1), one(e, 3)) for e in map(message, scanner.get(3, []))],
        "log": timed(player, 7), "databank": timed(player, 8),
        "goals": [g.decode("utf-8", "replace") for g in goals.get(2, [])],
        # the escape pod is a scene object, everything else the player built or filled is global
        "world": world(shared + entities.get("EscapePod", []), db),
    }


def day(clock):
    return int(clock // DAY) + 1


def shown(db, numbers):
    return ", ".join(sorted(tech(db, n) for n in set(numbers))) or "none"


def built_count(m):
    return sum(count for _, done, count in m["world"]["built"] if done)


def stored(m):
    total = Counter()
    for *_, items in m["world"]["containers"]:
        total.update(items)
    return total


def md(m):
    db, info, w = names(), m["info"], m["world"]
    mode = info.get("gameMode")
    L = [f"# {NAME}: {m['slot']}", "", "## At a glance", ""]
    L += bullets([("Game mode", MODES.get(mode, f"mode number {mode}")), ("Game build", str(info.get("changeSet", ""))),
                  ("Game time in the slot header", duration(info.get("gameTime", 0))), ("In-game day", day(m["clock"])),
                  ("Depth where you are", None if m["depth"] is None else f"{m['depth']} m"),
                  ("Health / food / water", " / ".join(f"{m['vitals'][k]:.0f}" for k in ("Health", "Food", "Water"))),
                  ("Infected", m["sick"]), ("Blueprints known", len(set(m["known"]))), ("Objects scanned", len(set(m["scanned"]))),
                  ("Databank entries", len(m["databank"])), ("Story goals reached", len(m["goals"])),
                  ("Items on you", len(m["bag"]) + len(m["equipment"])), ("Items in storage", sum(stored(m).values())),
                  ("Built pieces and furniture", built_count(m)), ("Bases", len(w["bases"])), ("Vehicles", len(w["vehicles"]))])
    if not db:
        L += ["Items and blueprints are shown as ids: build the names table with tools/subnautica_names.py.", ""]
    L += ["## Vitals", ""] + table(["Vital", "Value"], [(k, f"{v:.1f}") for k, v in m["vitals"].items()])

    L += [f"## Inventory ({len(m['bag'])} items)", ""]
    counts = Counter(item for item, _ in m["bag"])
    L += table(["Item", "Count", "Battery charge"],
               [(item, c, ", ".join(f"{a:.0f} of {b:.0f}" for name, charge in m["bag"] if name == item and charge for a, b in [charge]))
                for item, c in sorted(counts.items())])
    L += ["### Equipped", ""] + table(["Slot", "Item"], m["equipment"].items())
    L += ["### Quick slots", ""] + table(["Key", "Item"], [(i + 1, item) for i, item in enumerate(m["quick"]) if item])

    total = stored(m)
    L += [f"## Storage ({sum(total.values())} items)", ""] + table(["Item", "Count"], sorted(total.items()))
    L += [f"### Containers ({len(w['containers'])} holding something)", ""]
    L += table(["Where", "Container", "Depth (m)", "Contents"], sorted(
        ((where, kind, d, ", ".join(f"{k} x{c}" if c > 1 else k for k, c in sorted(items.items()))) for kind, where, d, items in w["containers"]),
        key=lambda r: (r[0], r[1], r[2] or 0, r[3])))
    L += ["### Lying outside containers", ""] + table(["Item", "Count"], sorted(w["loose"].items()))

    L += [f"## Vehicles ({len(w['vehicles'])})", ""] + table(
        ["Vehicle", "Name", "Depth (m)", "Health", "Energy", "Modules"],
        [(v["kind"], v["name"], v["depth"], "not stored" if v["health"] is None else f"{v['health']:.0f}",
          f"{v['energy']:.0f} of {v['capacity']:.0f}" if v["capacity"] else "", ", ".join(v["modules"])) for v in w["vehicles"]])

    kinds = list(dict.fromkeys(k for b in w["bases"] for k in sorted(b["cells"])))
    L += [f"## Bases ({len(w['bases'])})", ""] + table(
        ["Base", "Depth of origin (m)", *kinds], [(i + 1, b["depth"], *[b["cells"].get(k, 0) for k in kinds]) for i, b in enumerate(w["bases"])])
    L += ["### Built pieces and furniture", ""] + table(
        ["Piece", "State", "Count"], [(a, "finished" if done else "unfinished", c) for a, done, c in w["built"]])

    L += ["## Beacons", ""] + table(["Label", "Depth (m)"], w["beacons"])

    learnable = [int(n) for n in db.get("blueprints", [])]
    have = set(m["known"])
    L += ["## Blueprints", ""]
    if learnable:
        missing = [n for n in learnable if n not in have]
        L += [f"### Learned: {len(learnable) - len(missing)} of {len(learnable)}", "", shown(db, [n for n in learnable if n in have]), "",
              f"### Missing: {len(missing)}", "", shown(db, missing), "",
              "### Also known (food, water and other entries outside that list)", "", shown(db, have - set(learnable)), ""]
    else:
        L += [shown(db, have), ""]
    L += ["### Fragments in progress", ""] + table(["Blueprint", "Fragments counted"], [(tech(db, a), b) for a, b in m["fragments"]])
    L += [f"## Scanned ({len(set(m['scanned']))})", "", shown(db, m["scanned"]), ""]
    L += [f"## Analysed materials ({len(set(m['analyzed']))})", "", shown(db, m["analyzed"]), ""]
    L += [f"## Tools used ({len(set(m['used']))})", "", shown(db, m["used"]), ""]
    for title, key in (("Databank entries", "databank"), ("PDA log", "log")):
        L += [f"## {title} ({len(m[key])})", "", "Entries are the game's own keys, in the order they arrived.", ""]
        L += table(["In-game day", "Entry"], [(day(t), words(k)) for k, t in m[key]])
    L += [f"## Story goals reached ({len(m['goals'])})", "", "The game keeps no fixed list in the save, so nothing is marked missing.", "",
          ", ".join(words(g) for g in m["goals"]) or "none", ""]
    L += ["## Not read", "", "BatchObjects and CellsCache (loose items, creatures and plants by map cell), walls, hatches and windows "
          "of bases, growth of plants and eggs, creatures in containment, reactor contents, time capsules (other players' messages) "
          "and screenshots.", ""]
    return L


def row(m):
    return m["slot"], {
        "In-game day": day(m["clock"]), "Blueprints": len(set(m["known"])), "Scanned": len(set(m["scanned"])),
        "Databank": len(m["databank"]), "Story goals": len(m["goals"]), "Items held": len(m["bag"]) + sum(stored(m).values()),
        "Built pieces": built_count(m), "Vehicles": len(m["world"]["vehicles"])}


def seen(m):
    db = names()
    return {"Blueprints": sorted({tech(db, n) for n in m["known"]}), "Story goals": [words(g) for g in m["goals"]]}


def latest(files):
    """The newest save of every slot."""
    return list({str(Path(f).parent): f for f in files}.values())
