"""Rebel Galaxy saves (savegame_dat*.zbs): a zlib stream of length-prefixed records.

No public format description exists. Read here: the header, the player's ship and
weapons, and every named record (ships, stations, sectors, missions, people)."""
import re, struct, zlib
from collections import Counter
from math import ceil

from lib.common import SaveError, base, blob, bullets, duration, mtime, table, when
from lib import rebelgalaxy_stations
from lib.rebelgalaxy_pak import catalogue
from lib.rebelgalaxy_save import FACTIONS, parse

NAME = "Rebel Galaxy"
SUFFIXES = (".zbs", ".zbs_bkup")
ROOTS = ("/mnt/*/Backup/Documents/My Games/Double Damage Games/RebelGalaxy",
         "/mnt/*/Documents/My Games/Double Damage Games/RebelGalaxy",
         "~/Documents/My Games/Double Damage Games/RebelGalaxy",
         "~/Games/Heroic/Prefixes/default/*/pfx/drive_c/users/steamuser/Documents/My Games/Double Damage Games/RebelGalaxy",
         "/mnt/nobara-data/Backup/user/RebelGalaxy/snapshots")  # written by Rega-Save; the history comes from these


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
    try:
        game_save = parse(d)
    except (ValueError, IndexError, struct.error) as e:
        raise SaveError(f"cannot read this Rebel Galaxy save: {e}") from e
    player = game_save["player"]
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
    game = catalogue() or {"commodities": {}, "items": []}
    items = {i["id"] & 0xFFFFFFFF: i for i in game["items"] if i["id"]}
    good = lambda n: game["commodities"].get(n, (f"Commodity {n}", None))[0]
    gear = lambda entries: sorted((items[i]["group"], items[i]["name"], items[i]["price"], mult) if i in items
                                  else ("", f"Item {i}", None, mult) for i, mult in entries)
    boards_by_station = {p["name"]: p["missions"] for p in game_save["places"] if p["missions"]}
    markets_by_place = {p["name"]: {"history": p["history"], "reference": [x[:3] for x in p["reference"]]}
                        for p in game_save["places"] if any(map(any, p["history"]))}
    fleet_numbers = {}
    for o in game_save["objects"]:
        row_ = fleet_numbers.setdefault(o["name"], [0, o["hull"], o["hull"], 0.0, 0.0])
        row_[0] += 1
        row_[1], row_[2] = min(row_[1], o["hull"]), max(row_[2], o["hull"])
        row_[3] = max(row_[3], max(s[0] for s in o["shields"]))
        row_[4] = max(row_[4], max(s[1] for s in o["shields"]))
    return {"path": str(path), "version": game_save["version"], "play_seconds": game_save["play_seconds"],
            "saved_at": game_save["saved_at"], "ship_name": game_save["ship_name"], "tracked": game_save["tracked"],
            "credits": player["credits"], "net_worth": game_save["net_worth"], "ship": ship, "weapons": weapons,
            "hull": player["hull"], "shields": player["shields"], "position": player["position"],
            "cargo": [(good(i), units, "mission cargo" if flag else "") for i, flag, units in player["cargo"]],
            "fitted": gear(game_save["fitted"]), "stored": gear(game_save["stored"]),
            "standing": game_save["standing"], "accepted": game_save["missions"], "object_numbers": fleet_numbers,
            "stations": stations, "ships": ships, "objects": objects, "sectors": sectors,
            "missions": [(title, text, ", ".join(names)) for text, (title, names) in missions.items()],
            "boards": boards_by_station, "markets": markets_by_place}


KINDS = (("Bounty on a named pirate", r"Bounty|Tyrant|Interloper"), ("Assassination", r"Junk Field|Anonymous|Target|Get "),
         ("Cargo haul", r"Haul|Delivery| to |Slaves|Organs"), ("Source and deliver order", r"Source Order"), ("Dead drop", r"Drop"),
         ("Piracy", r"Piracy|Booty|Chop Shop|Contraband"), ("Escort", r"Escort|Bodyguard|Passage"),
         ("Rescue or distress call", r"Rescue|Distress|Friend|Protection|Extrication"),
         ("Fight over a mining field", r"\bOre\b"),
         ("Battle or patrol fight", r"Carnage|Clash|Hunt|Devils|Morass|Bushwhack|Siege|Skirmish|War|Aid|Relief|Attack|Assault|Storm|Swarm|Fleet|Vulnerable|Them"))


# The game's public names (display names in FACTIONS.DAT). Player, Neutral and AntiPlayer have none.
PUBLIC = {"Human Neutral": "Citizenry", "Human Military": "System Militia", "Human Pirate": "Red Devil Cartel",
          "Scrapgut Pirate": "DoubleJack Thugs", "Korian Pirate": "Korian Outsiders", "Smugglers": "Outsiders",
          "Merchant Guild": "Merchant's Guild", "Mercenary Guild": "Mercenaries' Guild", "Harvester Guild": "Harvester's Guild",
          "Murath Scavenger": "Murath Scavengers", "Greel Syndicate": "Greel Syndicate", "Viriax": "Viriax",
          "Lightborne": "Lightborne Cult", "Militia Deserters": "Militia Deserters"}
STATUS = ("Hostile", "Friendly", "Neutral")  # relation codes 0, 1, 2


GUILDS = ("Merchant Guild", "Mercenary Guild", "Harvester Guild")


def rank(standing):
    """Guild rank as RebelGalaxy.exe works it out: 0 below 500, then one rank for every 50 started."""
    return 0 if standing < 500 else max(1, ceil((standing - 500) / 50))


def standings(row):
    """(public name, status, standing, guild rank) from the player's own row, best standing first.
    The game itself turns Hostile at -300 and Friendly at 300."""
    rows = [(PUBLIC[f], STATUS[c], round(v, 1), rank(v) if f in GUILDS else "") for f, (c, v) in zip(FACTIONS, row) if f in PUBLIC]
    return sorted(rows, key=lambda r: -r[2])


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


def whole(v):
    """Rounded, or blank for the unset (not a number) floats the game writes."""
    return round(v) if abs(v) < 1e12 else None


def fold(title, body):
    return ["<details>", f"<summary>{title}</summary>", "", *body, "</details>", ""]


def md(m):
    missions = [(title or "Message", kind(title), reward(text), who, text) for title, text, who in m["missions"]]
    offered = [r for _, _, r, _, _ in missions if r]
    L = [f"# {NAME}: {m['ship_name']}", "", f"_Source: `{base(m['path'])}`_", "", "## At a glance", ""]
    L += bullets([("Ship", f"{m['ship_name']}, {m['ship'][1].lower() if m['ship'] else 'class unknown'}"), ("Credits", m["credits"]),                   ("Play time", duration(m["play_seconds"])),
                  ("Tracked mission", m["tracked"]), ("Weapons fitted", len(m["weapons"])),
                  ("Missions and messages held", len(missions)),
                  ("Rewards quoted in them", f"{sum(offered):,} credits over {len(offered)} offers" if offered else None),
                  ("Sectors recorded", len(m["sectors"])), ("Stations in the save", len(m["stations"])),
                  ("Ships in the saved world", sum(m["ships"].values())), ("File time", when(mtime(m["path"]))),
                  ("Save version", m["version"])])
    L += ["## Your ship", ""] + bullets([("Hull points", whole(m["hull"])), ("Position", ", ".join(f"{v:,.0f}" for v in m["position"])),
                                        ("Saved on", when(m["saved_at"]))])
    L += ["Each shield side stores two numbers; the first changes between saves, the second is steady.", ""]
    L += table(["Shield side", "First", "Second"], [(n + 1, whole(a), whole(b)) for n, (a, b) in enumerate(m["shields"])])
    L += ["## Cargo hold", ""] + table(["Good", "Units", "Note"], m["cargo"])
    L += ["## Weapons fitted", ""] + table(["Weapon", "Type"], [(a, weapon(b)) for a, b in m["weapons"]])
    L += ["## Fitted equipment", ""] + table(["Kind", "Item", "Game file price", "Stored multiplier"], m["fitted"])
    L += ["## Stored equipment", ""] + table(["Kind", "Item", "Game file price", "Stored multiplier"], m["stored"])
    L += ["## Faction standing", ""] + table(["Name", "Status", "Standing", "Guild rank"], standings(m["standing"][0]))
    shown = [i for i, f in enumerate(FACTIONS) if f in PUBLIC]
    L += fold("Standing of every faction with every other", table(["Faction", *[PUBLIC[FACTIONS[i]] for i in shown]], [
        (PUBLIC[FACTIONS[i]], *[whole(m["standing"][i][j][1]) for j in shown]) for i in shown]))
    L += ["## Missions accepted or running", ""] + table(["Title", "Reward", "Units", "Client or cargo", "Target", "From"], [
        (x["title"], x["reward"] or None, x["units"] or None, x["client"], x["target"], x["station"]) for x in m["accepted"] if x["title"]])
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
    L += ["## Hull and shields of everything in the saved world", ""]
    L += table(["Object", "Count", "Hull low", "Hull high", "Shield first (most)", "Shield second (most)"], sorted(
        ((n, c, whole(lo), whole(hi), whole(a), whole(b)) for n, (c, lo, hi, a, b) in m["object_numbers"].items()), key=lambda r: -r[1]))
    L += rebelgalaxy_stations.md(m)
    L += ["## Not listed", "", "The whole file is read. Numbers whose meaning is not known (kill-style counters, timers, rotations, internal ids) are left out.", ""]
    return L


def row(m):
    return m["ship_name"], {"Class": m["ship"][1] if m["ship"] else None, "Credits": m["credits"],                             "Play time": duration(m["play_seconds"]), "Hours": round(m["play_seconds"] / 3600, 2),
                            "Tracked mission": m["tracked"], "Missions held": len(m["missions"]), "Sectors": len(m["sectors"]),
                            "Stations": len(m["stations"]), "Ships in world": sum(m["ships"].values())}


def seen(m):
    return {"Weapons": [w for w, _ in m["weapons"]], "Sectors": m["sectors"], "Stations": list(m["stations"])}


def current(files):
    """Publish only the career being played. Ship names change and repeat between careers, but each
    new game builds its own set of stations, so a save belongs if it shares most of the newest one's."""
    worlds = {}
    for f in files:
        try:
            worlds[f] = set(read(f)["stations"])
        except (SaveError, OSError, ValueError, struct.error):
            continue
    newest = list(worlds.values())[-1] if worlds else set()
    return [f for f, w in worlds.items() if len(w & newest) > len(newest) / 2]


def latest(files):
    """Newest save of each career. A career keeps its stations when the ship changes, so one that
    shares most of its stations with an already kept, newer save is the same career."""
    kept = []
    for f in reversed(files):
        try:
            w = set(read(f)["stations"])
        except (SaveError, OSError, ValueError, struct.error):
            continue
        if not any(len(w & seen) > len(w) / 2 for _, seen in kept):
            kept.append((f, w))
    return [f for f, _ in kept]
