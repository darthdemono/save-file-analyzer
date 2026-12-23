"""Offworld Trading Company: the skirmish save, profile statistics, scenario results and replays.

SaveGame.bin is a dump of the game's internal objects with no field names, so only
what is self-describing (settings, names) is read from it."""
import glob, os, re
import xml.etree.ElementTree as ET

from lib.common import SaveError, blob, bullets, mtime, table, when

NAME = "Offworld Trading Company"
ROOTS = ("/mnt/*/Backup/Documents/My Games/Offworld", "/mnt/*/Documents/My Games/Offworld",
         "~/Documents/My Games/Offworld",
         "~/Games/Heroic/Prefixes/default/*/pfx/drive_c/users/steamuser/Documents/My Games/Offworld")
SUFFIXES = ("SaveGame.bin",)
MAGIC = b"\xef\xbe\xed\xde"
SETTING = re.compile(r"(MAPSIZE|GAMESPEED|RESOURCEMINIMUM|RESOURCEPRESENCE|GAMESETUP|RULES|MAPCLASS|LATITUDE|TERRAIN)_(\w+)")


def strings(d):
    """Strings stored with a one-byte length in front."""
    for m in re.finditer(rb"[ -~]+", d):
        run, at = m.group(), m.start()
        # the length byte may itself be printable, so try both readings
        for start in (at - 1, at):
            size = d[start] if start >= 0 else 0
            if 2 <= size <= at + len(run) - start - 1:
                yield start, d[start + 1 : start + 1 + size].decode("ascii")
                break


def names(d, limit):
    skip = ("Unassigned", "Random")
    found = (s for _, s in strings(d[:limit]) if re.fullmatch(r"[A-Z][a-z]+[A-Za-z]*( [A-Z][a-z]+)?(-\d+)?", s))
    return list(dict.fromkeys(s for s in found if len(s) > 2 and s not in skip))


def varint(d, p):
    v = shift = 0
    while True:
        b = d[p]
        p += 1
        v |= (b & 127) << shift
        shift += 7
        if b < 128:
            return v, p


def stats(path):
    """Count, then name and zig-zag value pairs."""
    d = blob(path)
    count, p = varint(d, 0)
    out = []
    for _ in range(count >> 1):  # integers are zig-zag, string lengths are not
        size, p = varint(d, p)
        name = d[p : p + size].decode("utf-8", "replace")
        v, p = varint(d, p + size)
        out.append((name.replace("_", " "), v >> 1 ^ -(v & 1)))
    return out


def scenarios(path):
    root = ET.fromstring(blob(path).decode("utf-8-sig"))
    return [(mod.findtext("ModName"), s.findtext("Name"), s.findtext("Score"))
            for mod in root.iter("Mod") for s in mod.iter("Scenario")]


def match(path):
    d = blob(path)
    if not d.startswith(MAGIC):
        raise SaveError("not an Offworld save or replay")
    head = d[:4000].decode("latin-1")
    version = re.search(r"\d+\.\d+\.\d{5}", head)
    return {"size": len(d), "settings": list(dict.fromkeys((a, b) for a, b in SETTING.findall(head))),
            "version": version[0] if version else None, "players": names(d, 4000)}


def group(stat):
    """Which part of the game a profile counter belongs to."""
    for word, title in (("BLACKMARKET", "Black market actions used"), ("WON ", "Skirmish wins"), ("WIN ", "Skirmish wins"),
                        ("FINISHED", "Campaign and tutorial"), ("BUILDINGCLASS", "Buildings")):
        if stat.startswith(word):
            return title
    return "Market events and feats"


def read(path):
    skirmish = os.path.dirname(str(path))
    cloud = os.path.dirname(skirmish)
    top = os.path.dirname(cloud)
    m = {"path": str(path), **match(path), "names": names(blob(path), 250000), "stats": [], "scenarios": [], "replays": []}
    for key, reader, file in (("stats", stats, "Stats.bin"), ("scenarios", scenarios, "ScenariosSave.bin")):
        if os.path.isfile(os.path.join(cloud, file)):
            m[key] = reader(os.path.join(cloud, file))
    for replay in sorted(glob.glob(os.path.join(glob.escape(top), "Replays", "*.bin")), key=mtime):
        try:
            r = match(replay)
        except (SaveError, OSError):
            continue
        m["replays"].append((os.path.basename(replay), when(mtime(replay)), r["size"], ", ".join(r["players"])))
    return m


def md(m):
    L = [f"# {NAME}: skirmish save and profile", "", "## At a glance", ""]
    stats = dict(m["stats"])
    market = {k: v for k, v in stats.items() if k.startswith("BLACKMARKET")}
    L += bullets([("Opponents in the saved match", max(len(m["players"]) - 1, 0)), ("Replays kept", len(m["replays"])),
                  ("Scenarios completed", len(m["scenarios"])), ("Black market actions used", f"{sum(market.values())}, {len(market)} different kinds"),
                  ("Favourite black market action", max(market, key=market.get).removeprefix("BLACKMARKET ").title() if market else None),
                  ("Shortages triggered", stats.get("TriggeredShortage")), ("Surpluses triggered", stats.get("TriggeredSurplus")),
                  ("Perfect production runs", stats.get("PerfectProduction"))])
    L += ["## Saved match", ""]
    L += bullets([("Save", m["path"]), ("Saved", when(mtime(m["path"]))), ("Game version", m["version"]), ("Size in bytes", m["size"])])
    L += ["## Match settings", ""] + table(["Setting", "Value"], [(a.title(), b.title()) for a, b in m["settings"]])
    L += ["## Players", ""] + table(["Name"], [[p] for p in m["players"]])
    others = [s for s in m["names"] if s not in m["players"]]
    L += ["## Other names held in the match", ""] + table(["Name"], [[s] for s in others])
    L += ["## Profile statistics", ""]
    for title in dict.fromkeys(group(a) for a, _ in sorted(m["stats"])):
        rows = [(a.removeprefix("BLACKMARKET ").removeprefix("BUILDINGCLASS "), b) for a, b in m["stats"] if group(a) == title]
        L += [f"### {title}", ""] + table(["Figure", "Count"], sorted(rows, key=lambda r: (-r[1], r[0])))
    L += ["## Scenarios completed", ""] + table(["Mod", "Scenario", "Score"], m["scenarios"])
    L += ["## Replays kept", ""] + table(["File", "Recorded", "Bytes", "Players"], m["replays"])
    L += ["## Not decoded", "",
          "Money, stockpiles, stock prices and buildings are in the save as unnamed binary fields and are not listed.", ""]
    return L


def row(m):
    won = dict(m["stats"])
    return "Profile", {"Version": m["version"], "Players": len(m["players"]), "Replays": len(m["replays"]),
                       "Scenarios completed": len(m["scenarios"]), "Figures tracked": len(won)}


def seen(m):
    return {"Scenarios": [s for _, s, _ in m["scenarios"]], "Statistics": [a for a, _ in m["stats"]]}
