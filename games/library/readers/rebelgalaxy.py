"""Rebel Galaxy saves (savegame_dat*.zbs): a zlib stream of length-prefixed records.

No public format description exists. Read here: the header, the player's ship and
weapons, and every named record (ships, stations, sectors, missions, people)."""
import os, re, struct, zlib
from collections import Counter

from lib.common import SaveError, base, blob, bullets, duration, mtime, table, when

NAME = "Rebel Galaxy"
SUFFIXES = (".zbs", ".zbs_bkup")
ROOTS = ("/mnt/*/Backup/Documents/My Games/Double Damage Games/RebelGalaxy",
         "/mnt/*/Documents/My Games/Double Damage Games/RebelGalaxy",
         "~/Documents/My Games/Double Damage Games/RebelGalaxy",
         "~/Games/Heroic/Prefixes/default/*/pfx/drive_c/users/steamuser/Documents/My Games/Double Damage Games/RebelGalaxy")


def strings(d):
    """(offset, text) for every u16-length-prefixed UTF-8 string."""
    out, end = [], 0
    for m in re.finditer(rb"(?=[\x03-\xff][\x00-\x01][ -~\xc2-\xc3])", d):
        p = m.start()
        if p < end:
            continue
        size = d[p] | d[p + 1] << 8
        raw = d[p + 2 : p + 2 + size]
        if len(raw) != size:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if text.isprintable():
            out.append((p, text))
            end = p + 2 + size
    return out


def pretty(path):
    parts = path.split("/")
    return f"{parts[-2]} / {parts[-1].rsplit('.', 1)[0]}".replace("_", " ").title()


def read(path):
    try:
        d = zlib.decompressobj().decompress(blob(path))
    except zlib.error as e:
        raise SaveError(f"not a Rebel Galaxy save: {e}") from e
    if len(d) < 200 or struct.unpack_from("<H", d, 0)[0] > 500:
        raise SaveError("not a Rebel Galaxy save")
    play, other = struct.unpack_from("<2d", d, 10)
    p, head = 28, []
    for _ in range(2):
        size = struct.unpack_from("<H", d, p)[0]
        head.append(d[p + 2 : p + 2 + size].decode("utf-8", "replace"))
        p += 2 + size
    credits, *counters = struct.unpack_from("<19I", d, p)
    found = strings(d)
    ship, weapons, entities, plain = None, [], [], []
    i = 0
    while i < len(found):
        off, text = found[i]
        nxt = found[i + 1] if i + 1 < len(found) else (0, "")
        if nxt[1].startswith("MEDIA/") and nxt[0] == off + 2 + len(text.encode()):
            kind = nxt[1]
            if "/PLAYERSHIPS/" in kind and ship is None:
                ship = (text, pretty(kind).split(" / ")[-1])
            elif "/WEAPONS/" in kind:  # the player's ship comes first; later turrets belong to others
                if ship and not entities and "/PLAYER_" in kind:
                    weapons.append((text, pretty(kind).split("Player ", 1)[-1]))
            else:
                entities.append((text, kind))
            i += 2
            continue
        if not text.startswith("MEDIA/"):
            plain.append((off, text))
        i += 1
    stations = {name: pretty(k) for name, k in entities if "STATION" in k or "GUILD" in k}
    ships = Counter((name, pretty(k)) for name, k in entities if "/SHIPS/" in k and name not in stations)
    objects = Counter(pretty(k) for _, k in entities if "/OBJECTS/" in k)
    # sector records are fixed-size blocks, so their names are evenly spaced near the end
    sectors = [t for (o, t), (o2, _) in zip(plain, plain[1:]) if 3300 < o2 - o < 3420]
    missions, people = {}, set()
    for j, (off, text) in enumerate(plain):
        if len(text) > 70 and " " in text and j:
            names = [t for _, t in plain[j + 1 : j + 3] if len(t) < 45]
            missions.setdefault(text, (plain[j - 1][1] if len(plain[j - 1][1]) < 60 else "", names))
    known = set(sectors) | set(stations)
    for _, names in missions.values():
        people.update(n for n in names if len(n.split()) >= 2 and n not in known)
    return {"path": str(path), "version": struct.unpack_from("<H", d, 0)[0], "play_seconds": play, "second_clock": other,
            "ship_name": head[0], "tracked": head[1], "credits": credits, "counters": counters, "ship": ship,
            "weapons": weapons, "stations": stations, "ships": ships, "objects": objects, "sectors": sectors,
            "missions": [(title, text, ", ".join(names)) for text, (title, names) in missions.items()]}


def md(m):
    L = [f"# {NAME}: {base(m['path'])}", ""]
    L += bullets([("Folder", os.path.dirname(m["path"])), ("File time", when(mtime(m["path"]))),
                  ("Ship name", m["ship_name"]), ("Ship class", m["ship"][1] if m["ship"] else None),
                  ("Credits", m["credits"]), ("Play time", duration(m["play_seconds"])), ("Tracked mission", m["tracked"]),
                  ("Save version", m["version"])])
    L += ["## Weapons fitted", ""] + table(["Weapon", "Type"], m["weapons"])
    L += ["## Missions and messages held", ""]
    L += table(["Title", "Text", "Who and where"], m["missions"])
    L += ["## Sectors recorded", ""] + table(["Sector"], [[s] for s in m["sectors"]])
    L += ["## Stations", ""] + table(["Station", "Type"], sorted(m["stations"].items()))
    L += ["## Ships present in the saved world", ""]
    L += table(["Name", "Type", "Count"], sorted(((a, b, c) for (a, b), c in m["ships"].items()), key=lambda r: (-r[2], r[0])))
    L += ["## Objects present in the saved world", ""] + table(["Object", "Count"], m["objects"].most_common())
    L += ["## Header counters", "", "Sixteen or so counters follow the credits. The file does not name them, so they are listed by position.", ""]
    L += table(["Position", "Value"], list(enumerate(m["counters"], 1)))
    L += ["## Not decoded", "", "Cargo hold, ship upgrades and faction standing are stored as numeric identifiers and are not listed.", ""]
    return L


def row(m):
    return m["ship_name"], {"Class": m["ship"][1] if m["ship"] else None, "Credits": m["credits"],
                      "Play time": duration(m["play_seconds"]), "Tracked mission": m["tracked"], "Weapons": len(m["weapons"]),
                      "Missions held": len(m["missions"])}


def seen(m):
    return {"Weapons": [w for w, _ in m["weapons"]], "Sectors": m["sectors"], "Stations": list(m["stations"])}


def latest(files):
    """Newest save of each ship, since each ship name is a separate career."""
    newest = {}
    for f in files:
        try:
            newest[read(f)["ship_name"]] = f
        except (SaveError, OSError, ValueError, struct.error):
            continue
    return list(newest.values())
