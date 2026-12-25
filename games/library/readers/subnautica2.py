"""Subnautica 2: save slot header, settings files and the game's offline telemetry log (a plain event list).
The world itself is Oodle (Kraken) compressed; lib/sn2_world.py unpacks it when the optional pyooz package is installed."""
import json, os, re, struct
from collections import Counter

from lib.common import SaveError, blob, bullets, duration, find as find_files, mtime, table
from lib.gvas import Gvas, flatten
from lib.sn2_world import depth, name as words, world

NAME = "Subnautica 2"
SUFFIXES = (".sav",)
_TAIL = "AppData/Local/Subnautica2/Saved/SaveGames"
ROOTS = (f"~/Games/Heroic/Prefixes/Subnautica 2/drive_c/users/*/{_TAIL}", f"/mnt/*/Backup/{_TAIL}", f"/mnt/*/{_TAIL}")
SKIP = re.compile("sonar_|client_install_guid|_id$|_guid$")  # account and machine identifiers stay out of reports


def find(roots):
    """Oldest first, with the save slots after the telemetry logs so "the newest save" is a world."""
    return sorted(find_files(roots, SUFFIXES), key=lambda p: ("savegame_" in os.path.basename(p), mtime(p)))


def events(data):
    """(name, fields) records: length, name, length, JSON."""
    p, out = 0, []
    while p + 8 <= len(data):
        size = struct.unpack_from("<I", data, p)[0]
        if not 0 < size <= 4096 or p + 4 + size + 4 > len(data):
            p += 1
            continue
        name = data[p + 4 : p + 4 + size].rstrip(b"\0")
        length = struct.unpack_from("<I", data, p + 4 + size)[0]
        start = p + 8 + size
        body = data[start : start + length]
        if not (name.replace(b"_", b"").isalnum() and body[:1] == b"{"):
            p += 1
            continue
        try:
            out.append((name.decode(), json.loads(body.rstrip(b"\0"))))
        except ValueError:
            pass
        p = start + length
    return out


def read(path):
    data = blob(path)
    name = os.path.basename(path)
    m = {"file": name, "bytes": len(data)}
    if "offlinetelemetry" in name:
        log = events(data)
        if not log:
            raise SaveError("no events in the telemetry log")
        return dict(m, kind="log", events=[(n, {k: v for k, v in f.items() if not SKIP.search(k)}) for n, f in log])
    g = Gvas(data)
    props = g.properties()
    m.update(kind="slot" if "savegame_" in name else "settings", engine=g.engine, branch=g.branch, cls=g.class_name.split("/")[-1])
    m["values"] = [(k, v) for k, v in flatten(props) if not re.search("(?i)userid|accountid|token|guid|email", k)]
    m["compressedBlocks"] = data.count(b"\xc1\x83\x2a\x9e")
    m["world"] = world(data) if m["kind"] == "slot" else None
    return m


def playing(log):
    """The last event logged inside a world; the lobby and shutdown events carry no day."""
    return next((f for _, f in reversed(log) if str(f.get("day_number", "")).isdigit()), log[-1][1])


BUILT = re.compile("^BP_(Base|Locker|SolarPanel|Hydroelectric|ThermalPlant|Fabricator|VehicleFabricator|BioBed|BioLab|BedSingle|MetalFarm|"
                   "MoonPool|DoubleSlidingDoor|SlidingDoor|CeilingLight|Light_Wall|LampCeiling|Ladder|ScannerStation|ProcessorStation|"
                   "ModificationStation|PowerTransmitter|PowerCellTerminal|BasicBatteryTerminal|CorridorInitial|RoomInitial|Spotlight)")
FOUND = re.compile("Plant_|BasePlant|RefundBox|Repairable|Lifepod|WelcomeCenter|Signal")  # world scenery, not player building


# The game's own event counters; bookkeeping ones (first spawn, UI fades) are left out.
TRACKED = (("UnlockableUnlocked", "Unlocked recipes, pieces and abilities"), ("UnlockedRecipeSeen", "Recipes looked at"),
           ("Craft", "Crafted"), ("Built", "Built"), ("Pickup", "Picked up"), ("Collect", "Collected"), ("Consume", "Eaten, drunk and used up"),
           ("Equip", "Equipped"), ("CompletedScan", "Completed scans by kind"), ("ScanDataExtraUnlock", "Extra scan unlocks"),
           ("DatabankEntrySeen", "Databank entries read"), ("DatacardCollected", "Data cards collected"),
           ("DialoguePlayed", "Conversations heard"), ("Biomods.Installed", "Bio mods installed"),
           ("Biomods.Uninstalled", "Bio mods removed"), ("AI.Attack.Bite", "Bitten by"), ("Creatures.Attack", "Attacked by"),
           ("Creatures.Attack.Infected", "Attacked by, while infected"), ("Station.Interact", "Stations used"),
           ("UI.Opened", "Screens opened"), ("Blight.DestroyedDamagePoint", "Blight damage points destroyed"),
           ("Blight.NodeStateTransition.Remediated", "Blight nodes remediated"), ("IncreaseInventory", "Inventory upgrades"))


def carried(w):
    """(your items, everything stored elsewhere) as {name: count}."""
    mine, stored = Counter(), Counter()
    for item in w["items"]:
        (mine if item.get("InventoryId") in w["own"] else stored)[words(item.get("ItemType", ""))] += item.get("Count", 1)
    return mine, stored


def world_report(w):
    mine, stored = carried(w)
    base = Counter({words(k): n for k, n in w["actors"].items() if BUILT.search(k) and not FOUND.search(k)})
    done = {who: sorted(set(map(words, g))) for who, g in w["goals"].items()}
    L = ["## At a glance", ""]
    vitals = [f"{k} {v[0]:.0f}" + (f" of {v[1]:.0f}" if k in ("Oxygen", "Health") else "") for k, v in w["vitals"].items()
              if k in ("Health", "Oxygen", "Food", "Water", "Energy")]
    L += bullets([("Depth where you are", f"{depth(w['position'])} m" if w["position"] else None), ("Vitals", ", ".join(vitals)),
                  ("Equipped", ", ".join(w["equipment"])), ("Bio abilities", ", ".join(f"{a}{' (active)' if on else ''}" for a, on in w["abilities"])),
                  ("Story goals reached", f"{len(done['Player'])} by the diver, {len(done['World'])} by the world"),
                  ("Scans completed", f"{len(w['scans'])} objects, {len(set(w['scans']))} kinds"),
                  ("Items on you", sum(mine.values())), ("Items in storage", sum(stored.values())),
                  ("Base and built objects", sum(base.values())), ("Vehicles", len(w["vehicles"])),
                  ("Map markers", sum(w["pings"].values())), ("Play time", duration(w["playSeconds"]) if w["playSeconds"] else None),
                  ("Respawns", w["tracked"].get("Analytics", {}).get("Respawns")), ("Deaths", w["tracked"].get("Die", {}).get("Player"))])
    L += ["## What you carry", ""] + table(["Item", "Count"], mine.most_common())
    L += ["## In storage", ""] + table(["Item", "Count"], stored.most_common())
    scans = Counter(w["scans"])
    L += [f"## Scanned ({len(scans)} kinds)", ""]
    for title, keep in (("Base pieces and tools", r"^(Base ?[Pp]iece|Basepiece|Tools) "), ("Everything else", "")):
        group = {k: n for k, n in scans.items() if (bool(re.match(keep, k)) if keep else not re.match(r"^(Base ?[Pp]iece|Basepiece|Tools) ", k))}
        L += [f"### {title} ({len(group)})", "", ", ".join(f"{re.sub(r'^(Base ?[Pp]iece|Basepiece|Tools) ', '', k)}{f' x{n}' if n > 1 else ''}"
                                                      for k, n in sorted(group.items())) or "none", ""]
    L += ["## Base", ""] + table(["Piece", "Count"], base.most_common())
    L += ["## Vehicles", ""] + table(["Chassis", "Broken", "Depth (m)"], [(a, "yes" if b else "no", c) for a, b, c in w["vehicles"]])
    L += ["## Exploration", ""] + table(["What", "Count"], w["opened"].most_common())
    L += ["### Map markers by kind", ""] + table(["Kind", "Markers"], w["pings"].most_common())
    L += ["### Creatures saved in the world", ""] + table(["Creature", "Count"], w["creatures"].most_common())
    for who, title in (("Player", "Story goals the diver has reached"), ("World", "Story goals the world has reached")):
        L += [f"## {title} ({len(done[who])})", "", ", ".join(done[who]) or "none", ""]
    for kind, label in TRACKED:
        counts = w["tracked"].get(kind)
        if counts:
            L += [f"## {label} ({len(counts)})", ""] + table(["What", "Times"], sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
    return L


def md(m):
    title = {"log": "play log", "slot": "save slot", "settings": "settings"}[m["kind"]]
    L = [f"# Subnautica 2 {title}: {m['file']}", "", f"_Source: `{m['file']}`_", ""]
    if m["kind"] != "log":
        if m["world"]:
            L += world_report(m["world"])
            L += ["## Save slot header", ""]
        L += bullets([("Engine", m["engine"]), ("Game build branch", m["branch"]), ("Save class", m["cls"]), ("Size", f"{m['bytes']:,} bytes")])
        L += table(["Name", "Value"], m["values"])
        if m["compressedBlocks"] and not m["world"]:
            L += ["## Not decoded", "", f"The world (position, inventory, base, story) is stored in {m['compressedBlocks']} Oodle-compressed "
                  "blocks. Install the optional pyooz package to read them.", ""]
        return L
    log = m["events"]
    last = playing(log)
    L += bullets([("Events logged", len(log)), ("First event", log[0][1].get("event_time")), ("Last event", last.get("event_time")),
                  ("Latest in-game day", last.get("day_number")), ("Game mode", last.get("game_mode")), ("Map", last.get("map_name")),
                  ("Game time", duration(float(last.get("game_time_seconds", 0))))])
    L += ["## Events by type", ""] + table(["Event", "Times"], Counter(n for n, _ in log).most_common())
    common = set(log[0][1])
    rows = []
    for n, f in log:
        detail = ", ".join(f"{k}={v}" for k, v in f.items() if k not in common and v not in ("", None))
        rows.append((f.get("day_number"), f.get("time_of_day"), n, detail))
    L += ["## Every event", ""] + table(["Day", "Time of day", "Event", "Details"], rows)
    L += ["## Fields of the latest event", ""] + table(["Field", "Value"], sorted(last.items()))
    return L


def latest(files):
    newest = {}
    for f in files:
        base = os.path.basename(f)
        if "savegame_" in base or "GameTelemetry" in base:
            newest[base] = f
    return sorted(newest.values(), key=lambda f: "savegame_" not in os.path.basename(f))  # the world first


def row(m):
    if m["kind"] == "log":
        last = playing(m["events"])
        return "Play log", {"Events": len(m["events"]), "In-game day": last.get("day_number"), "Last event": last.get("event_time")}
    cols = {"Bytes": m["bytes"], "Values": len(m["values"])}
    if m.get("world"):
        w = m["world"]
        mine, stored = carried(w)
        cols.update({"Story goals": len({g for v in w["goals"].values() for g in v}), "Scans": len(w["scans"]),
                     "Items held": sum(mine.values()) + sum(stored.values()), "Actors": sum(w["actors"].values())})
    return f"{m['kind'].title()} {m['file'].split('_live_')[0]}", cols


def seen(m):
    w = m.get("world")
    if not w:
        return {}
    return {"Scanned": sorted(set(w["scans"])), "Story goal": sorted({words(g) for v in w["goals"].values() for g in v})}
