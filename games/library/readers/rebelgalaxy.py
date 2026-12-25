"""Rebel Galaxy saves (savegame_dat*.zbs): a zlib stream of length-prefixed records.

No public format description exists. Read here: the header, the player's ship and
weapons, and every named record (ships, stations, sectors, missions, people)."""
import re, struct, zlib
from collections import Counter

from lib.common import SaveError, base, blob, bullets, duration, mtime, table, when
from lib import rebelgalaxy_stations
from lib.rebelgalaxy_pak import catalogue
from lib.rebelgalaxy_world import boards, markets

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
    worth, *counters = struct.unpack_from("<19I", d, p)  # the header figure is net worth, not cash
    found = strings(d)
    cash, ship, weapons, entities, plain = None, None, [], [], []
    end = None
    i = 0
    while i < len(found):
        off, text = found[i]
        nxt = found[i + 1] if i + 1 < len(found) else (0, "")
        if nxt[1].startswith("MEDIA/") and nxt[0] == off + 2 + len(text.encode()):
            kind = nxt[1]
            if "/PLAYERSHIPS/" in kind and ship is None:
                ship = (text, pretty(kind).split(" / ")[-1])
                end = nxt[0] + 2 + len(kind.encode())
                if len(d) >= end + 109:  # spendable credits sit at a fixed spot after the player ship path
                    cash = struct.unpack_from("<I", d, end + 105)[0]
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
    fitted = []
    if ship and catalogue():  # equipment is stored as item numbers between the player ship and the next object
        stop = next((o for o, t in found if o > end and t.startswith("MEDIA/") and "/PLAYER" not in t), end + 4000)
        block = d[end:stop]
        fitted = [(i["group"], i["name"], i["price"]) for i in catalogue()["items"]
                  if i["id"] and i["group"] != "Ships" and struct.pack("<I", i["id"] & 0xFFFFFFFF) in block]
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
            "ship_name": head[0], "tracked": head[1], "credits": cash, "net_worth": worth, "counters": counters, "ship": ship,
            "weapons": weapons, "fitted": sorted(fitted), "stations": stations, "ships": ships, "objects": objects, "sectors": sectors,
            "missions": [(title, text, ", ".join(names)) for text, (title, names) in missions.items()],
            "boards": boards(plain), "markets": markets(d, plain)}


KINDS = (("Bounty on a named pirate", r"Bounty|Tyrant|Interloper"), ("Assassination", r"Junk Field|Anonymous|Target|Get "),
         ("Cargo haul", r"Haul|Delivery| to |Slaves|Organs"), ("Source and deliver order", r"Source Order"), ("Dead drop", r"Drop"),
         ("Piracy", r"Piracy|Booty|Chop Shop|Contraband"), ("Escort", r"Escort|Bodyguard|Passage"),
         ("Rescue or distress call", r"Rescue|Distress|Friend|Protection|Extrication"),
         ("Fight over a mining field", r"\bOre\b"),
         ("Battle or patrol fight", r"Carnage|Clash|Hunt|Devils|Morass|Bushwhack|Siege|Skirmish|War|Aid|Relief|Attack|Assault|Storm|Swarm|Fleet|Vulnerable|Them"))


def post(what):
    """Station model name such as Asteroidstationneutral2, as a kind of place."""
    s = re.sub(r"asteroid|station|\d", "", what.lower()).removeprefix("n") if "military" in what.lower() else \
        re.sub(r"asteroid|station|\d", "", what.lower())
    return s.replace("smugglingoutpost", "smuggling outpost").replace("guild", " guild").strip().capitalize() or "Station"


def kind(title):
    return next((name for name, pattern in KINDS if re.search(pattern, title)), "Other named contract")


def reward(text):
    """Largest credit figure quoted in the mission text."""
    return max((int(v.replace(",", "")) for v in re.findall(r"(\d[\d,]*) credits?\b", text)), default=None)


def weapon(name):
    return " ".join(re.sub(r"(?i)(laser|turret)", r" \1 ", name).split()).capitalize()


def fleet(ships):
    """(maker, hull, count) over every ship in the saved world, ghosts counted with their hull."""
    out = Counter()
    for (_, path), n in ships.items():
        hull = path.split(" / ")[-1].replace(" Ghost", "")
        maker, _, rest = hull.removeprefix("Faction ").partition(" ")
        out[(maker, rest or "ship")] += n
    return sorted(((maker, hull, n) for (maker, hull), n in out.items()), key=lambda r: (r[0], -r[2]))


def fold(title, body):
    return ["<details>", f"<summary>{title}</summary>", "", *body, "</details>", ""]


def md(m):
    missions = [(title or "Message", kind(title), reward(text), who, text) for title, text, who in m["missions"]]
    offered = [r for _, _, r, _, _ in missions if r]
    L = [f"# {NAME}: {m['ship_name']}", "", f"_Source: `{base(m['path'])}`_", "", "## At a glance", ""]
    L += bullets([("Ship", f"{m['ship_name']}, {m['ship'][1].lower() if m['ship'] else 'class unknown'}"), ("Credits", m["credits"]), ("Net worth", m["net_worth"]),
                  ("Play time", duration(m["play_seconds"])),
                  ("Net worth per hour", round(m["net_worth"] / (m["play_seconds"] / 3600)) if m["play_seconds"] > 60 else None),
                  ("Tracked mission", m["tracked"]), ("Weapons fitted", len(m["weapons"])),
                  ("Missions and messages held", len(missions)),
                  ("Rewards quoted in them", f"{sum(offered):,} credits over {len(offered)} offers" if offered else None),
                  ("Sectors recorded", len(m["sectors"])), ("Stations in the save", len(m["stations"])),
                  ("Ships in the saved world", sum(m["ships"].values())), ("File time", when(mtime(m["path"]))),
                  ("Save version", m["version"])])
    L += ["## Weapons fitted", ""] + table(["Weapon", "Type"], [(a, weapon(b)) for a, b in m["weapons"]])
    L += ["## Fitted equipment", ""] + table(["Kind", "Item", "Shop price"], m["fitted"])
    L += ["## Missions held, by kind", "", "Kinds are sorted out from the titles.", ""]
    rows = []
    for name in sorted({k for _, k, _, _, _ in missions}):
        pay = [r for _, k, r, _, _ in missions if k == name and r]
        rows.append((name, sum(k == name for _, k, _, _, _ in missions), sum(pay) or None, max(pay, default=None)))
    L += table(["Kind", "Held", "Credits quoted", "Best single reward"], sorted(rows, key=lambda r: -r[1]))
    best = sorted((x for x in missions if x[2]), key=lambda x: -x[2])
    titles = Counter(t for t, _, _, _, _ in missions)
    L += ["### Titles held most often", ""] + table(["Title", "Held", "Kind"], [(t, n, kind(t)) for t, n in titles.most_common(20) if n > 1])
    L += ["### Twenty best paying", ""] + table(["Title", "Kind", "Reward", "Who and where"], [x[:4] for x in best[:20]])
    L += fold(f"All {len(missions)} missions and messages",
              table(["Title", "Reward", "Who and where"], [(t, r, who) for t, _, r, who, _ in sorted(missions, key=lambda x: (x[0], x[4]))]))
    L += fold("Full text of the twenty best paying",
              table(["Title", "Text"], [(x[0], x[4].replace("|", "/")) for x in best[:20]]))
    L += fold("Full text of other named contracts",
              table(["Title", "Text"], sorted({(t, text.replace("|", "/")) for t, k, _, _, text in missions if k == "Other named contract"})[:150]))
    L += [f"## Sectors recorded ({len(m['sectors'])})", "", ", ".join(sorted(m["sectors"])) or "none", ""]
    by_type = {}
    for station, what in m["stations"].items():
        by_type.setdefault(post(what.split(" / ")[-1]), []).append(station)
    L += [f"## Stations ({len(m['stations'])})", ""]
    for what, names in sorted(by_type.items(), key=lambda kv: -len(kv[1])):
        L += [f"### {what} ({len(names)})", "", ", ".join(sorted(names)), ""]
    L += [f"## Ships in the saved world ({sum(m['ships'].values()):,})", ""] + table(["Maker or faction", "Hull", "Ships"], fleet(m["ships"]))
    L += ["## Rocks, mines and crates in the saved world", ""] + table(["Object", "Count"], m["objects"].most_common())
    L += fold("Unnamed header counters, by position",
              ["The counters that follow the credits grow as the ship plays. The file does not name them.", ""]
              + table(["Position", "Value"], list(enumerate(m["counters"], 1))))
    L += rebelgalaxy_stations.md(m, reward)
    L += ["## Not decoded", "", "Cargo hold, faction standing and most per-object numbers in the save are not read yet.", ""]
    return L


def row(m):
    return m["ship_name"], {"Class": m["ship"][1] if m["ship"] else None, "Credits": m["credits"], "Net worth": m["net_worth"],
                            "Play time": duration(m["play_seconds"]), "Hours": round(m["play_seconds"] / 3600, 2),
                            "Tracked mission": m["tracked"], "Missions held": len(m["missions"]), "Sectors": len(m["sectors"]),
                            "Stations": len(m["stations"]), "Ships in world": sum(m["ships"].values())}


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
