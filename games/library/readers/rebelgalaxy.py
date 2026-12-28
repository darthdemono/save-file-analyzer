"""Rebel Galaxy saves (savegame_dat*.zbs): a zlib stream of length-prefixed records.

No public format description exists. Read here: the header, the player's ship and
weapons, and every named record (ships, stations, sectors, missions, people)."""
import re, struct, zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from math import ceil

from lib.common import SaveError, base, blob, bullets, chart, duration, mtime, table, when
from lib import rebelgalaxy_stations
from lib.rebelgalaxy_pak import catalogue
from lib.rebelgalaxy_save import FACTIONS, MODIFIERS, parse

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


_parsed = {}


def preload(files):
    """Parse every file once, on all cores; read() then answers from here."""
    todo = [f for f in files if f not in _parsed]
    with ProcessPoolExecutor() as pool:
        _parsed.update((f, m) for f, m in zip(todo, pool.map(_attempt, todo)) if m)


def _attempt(path):
    try:
        return parse_file(path)
    except (SaveError, OSError, ValueError, struct.error):
        return None  # read() parses it again and raises where the caller reports it


def read(path):
    return _parsed.get(path) or parse_file(path)


def parse_file(path):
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
    gear = lambda entries: sorted(
        ((items[i]["group"], items[i]["name"], items[i]["price"]) if i in items else ("", f"Item {i}", None))
        + (slot + 1 if secondary else None, ammo or None, mult) for i, secondary, slot, ammo, mult in entries)
    places = {p["name"]: {k: p[k] for k in ("position", "faction", "station_id", "visited", "event_target",
                                              "government", "economy", "population", "event")} for p in game_save["places"]}
    wanted = {p["station_id"] for p in places.values()}
    ids = {o["id"]: (o["name"], pretty(o["path"])) for o in game_save["objects"] if o["id"] in wanted and o["name"]}
    factions = Counter(o["faction"] for o in game_save["objects"])
    boards_by_station = {p["name"]: p["missions"] for p in game_save["places"] if p["missions"]}
    markets_by_place = {p["name"]: {"history": p["history"], "reference": [x[0] for x in p["reference"]], "updated": p["updated"]}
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
            "credits": player["credits"], "net_worth": game_save["net_worth"], "clock": game_save["clock"], "stats": game_save["stats"],
            **{k: game_save[k] for k in ("story_flags", "current_system", "difficulty_rank", "target_difficulty_rank")},
            "stance": player.get("stance", []), "modifiers": player.get("modifiers", []),
            "places": places, "ids": ids, "factions": factions, "unknown": game_save["unknown"], "ship": ship, "weapons": weapons,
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


# The game's statistics table, in the order the save writer loops over it; its 13th entry is unused.
STATS = ("Fighters destroyed", "Capital ships destroyed", "Torpedoes shot down", "Containers salvaged", "Completed side missions",
         "Asteroids mined", "Tractored objects", "Transponders hacked", "Bounties claimed", "Pirate lords hunted", "Merchants rescued",
         "Blockades broken")


GEAR = ["Kind", "Item", "Game file price", "Secondary hardpoint (inferred)", "Ammo (inferred)", "Stored multiplier"]


def stat(m, i):
    return m["stats"][i] if i < len(m["stats"]) else None


def stats(m, first):
    return [(name, stat(m, i), stat(m, i) - (stat(first, i) or 0)) for i, name in enumerate(STATS) if stat(m, i) is not None]


def faction(index):
    if index is None or index >= len(FACTIONS):
        return "none"
    return PUBLIC.get(FACTIONS[index], FACTIONS[index])


def texts(items):
    """{text: key}, one key for each different mission text."""
    return {text: f"T{n}" for n, text in enumerate(dict.fromkeys(t for t in items if t), 1)}


def appendix(saves):
    """One row per field with no section of its own, from every save's parser summary."""
    names = sorted({k for m, _ in saves for k in m["unknown"]})
    show = lambda v: f"{v:.6g}" if isinstance(v, float) else str(v)
    single, many = [], []
    for name in names:
        found = [(rebelgalaxy_stations.day(m["clock"]), m["unknown"][name]) for m, _ in saves if name in m["unknown"]]
        if all(f[0] == 1 for _, f in found):
            changes = []
            for d, f in found:
                if not changes or show(f[4]) != changes[-1][1]:
                    changes.append((d, show(f[4])))
            line = "; ".join(f"day {d}: {v[:120]}" for d, v in changes[-6:])
            single.append((name, len({show(f[4]) for _, f in found}), line))
        else:
            last = found[-1][1]
            lowest, highest = min(f[2] for _, f in found), max(f[3] for _, f in found)
            many.append((name, last[0], last[1], show(lowest)[:24], show(highest)[:24], show(last[4])[:24]))
    return ["Fields with no section of their own. Names marked inferred fit but are unproven; names that are only "
            "field or a position number have no known meaning.", "",
            "### One value per save", "", "The last six changes of each.", "",
            *table(["Field", "Different values", "Value by day"], single),
            "### Many records per save", "", "Records and distinct values are from the newest save that has the field; lowest and highest are over all saves.", "",
            *table(["Field", "Records", "Distinct", "Lowest", "Highest", "Newest sample"], many)]


def md(m, saves=None):
    """The whole report. m is the save shown as now; saves is [(save, file time)] in clock order."""
    saves = saves or [(m, mtime(m["path"]))]
    first, today = saves[0][0], rebelgalaxy_stations.day(m["clock"])
    boards = [x for items in m["boards"].values() for x in items]
    key_of = texts([x["text"] for x in boards + m["accepted"]] + [text for _, text, _ in m["missions"]])
    key = lambda text: key_of.get(text)
    missions = [(title or "Message", kind(title), reward(text), who, key(text)) for title, text, who in m["missions"]]
    visited = sorted(((p["visited"], location) for location, p in m["places"].items() if p["visited"]), reverse=True)
    L = [f"# {NAME}: {m['ship_name']}", "", f"_Source: `{base(m['path'])}`_", "", "## Now", ""]
    L += bullets([("Ship", m["ship_name"]), ("Class", m["ship"][1] if m["ship"] else "unknown"), ("Credits", m["credits"]),
                  ("Net worth", m["net_worth"]), ("Game day", today), ("Play time", duration(m["play_seconds"])),
                  ("Tracked mission", m["tracked"]),
                  ("Current system", f"slot {m['current_system']}"),
                  ("Difficulty rank", f"{m['difficulty_rank']:.1f}, moving toward {m['target_difficulty_rank']:.1f}"),
                  ("Story flags set", ", ".join(str(n) for n in range(32) if m["story_flags"] >> n & 1) or "none"),
                  ("Last station visited", rebelgalaxy_stations.station(visited[0][1], m)[0] if visited else None),
                  ("Saved on", when(m["saved_at"])), ("File time", when(mtime(m["path"]))), ("Save version", m["version"])])

    rows, last = [], None
    for s, written in saves:
        stand = {name: value for name, _, value, _ in standings(s["standing"][0])}
        row_ = (rebelgalaxy_stations.day(s["clock"]), when(written), s["ship_name"], s["credits"], s["net_worth"], stat(s, 4), stat(s, 8), stat(s, 0),
                stand.get("System Militia"), stand.get("Red Devil Cartel"), stand.get("Merchant's Guild"), s["tracked"])
        if row_[0:1] + row_[2:] != last:
            rows.append(row_)
        last = row_[0:1] + row_[2:]
    L += ["## Days", "", f"A game day is about {rebelgalaxy_stations.DAY} seconds on the save's clock, worked out from how price samples move between saves; "
          "the save stores no day number, so day 0 is the start of the career.", ""]
    L += table(["Day", "Saved on", "Ship", "Credits", "Net worth", "Side missions", "Bounties", "Fighters", "System Militia", "Red Devil Cartel",
                "Merchant's Guild", "Tracked mission"], rows)
    if len(rows) > 2:
        labels = range(1, len(saves) + 1)
        L += chart("Credits", labels, [s["credits"] for s, _ in saves]) + chart("Net worth", labels, [s["net_worth"] for s, _ in saves])

    before = {r[0]: r[2] for r in standings(first["standing"][0])}
    L += ["## Factions", ""] + table(["Name", "Status", "Standing", "Change since first save", "Guild rank"], [
        (name, status, value, round(value - before.get(name, value), 1), r) for name, status, value, r in standings(m["standing"][0])])
    shown = [i for i, f in enumerate(FACTIONS) if f in PUBLIC]
    L += fold("Standing of every faction with every other", table(["Faction", *[PUBLIC[FACTIONS[i]] for i in shown]], [
        (PUBLIC[FACTIONS[i]], *[whole(m["standing"][i][j][1]) for j in shown]) for i in shown]))

    L += ["## Ship", ""] + bullets([("Hull points", whole(m["hull"])), ("Position", ", ".join(f"{v:,.0f}" for v in m["position"]))])
    L += table(["Quadrant", "Hull", "Shield"], [(n + 1, whole(a), whole(b)) for n, (a, b) in enumerate(m["shields"])])
    L += ["### Software multipliers", "", "Only those that differ from 1.", ""]
    L += table(["Software", "Multiplier"], [(n, round(v, 3)) for n, v in zip(MODIFIERS, m["modifiers"]) if abs(v - 1) > 0.0005])
    L += ["### Ship's stance to factions", "", "This ship's own figure, -100 to 100: below -10 hostile, above 20 friendly.", ""]
    L += table(["Faction", "Stance"], [(PUBLIC[f], round(v, 1)) for f, v in zip(FACTIONS, m["stance"]) if f in PUBLIC])
    L += ["### Cargo hold", ""] + table(["Good", "Units", "Note"], m["cargo"])
    L += ["### Weapons fitted", ""] + table(["Weapon", "Type"], [(a, weapon(b)) for a, b in m["weapons"]])
    L += ["### Fitted equipment", ""] + table(GEAR, m["fitted"])
    L += fold(f"Stored equipment ({len(m['stored'])})", table(GEAR, m["stored"]))

    seen = {}
    for s, _ in saves:
        for x in s["accepted"]:
            seen.setdefault(x["instance_key"], rebelgalaxy_stations.day(s["clock"]))
    L += ["## Missions", "", "Text keys (T1 and on) point to the table of mission texts below.", "", "### Accepted or running", ""]
    issued = {p["station_id"]: rebelgalaxy_stations.station(location, m)[0] for location, p in m["places"].items()}
    L += table(["Title", "Reward", "Cargo units", "Packages (inferred)", "Client or cargo", "Target", "Issued at", "Destination system slot",
                "First seen, day", "Target position", "Text"], [
        (x["title"] or "(untitled)", x["reward"] or None, x["cargo_units"] or None, x["packages"] or None, x["client"], x["target"],
         issued.get(x["issuing_station_id"], x["station"]), x["destination_system"] if x["destination_system"] < 100 else None,
         seen.get(x["instance_key"]),
         "; ".join(", ".join(f"{v:,.0f}" for v in p) for p in x["points"]), key(x["text"])) for x in m["accepted"]])
    rows = []
    for name in sorted({k for _, k, _, _, _ in missions}):
        pay = [r for _, k, r, _, _ in missions if k == name and r]
        rows.append((name, sum(k == name for _, k, _, _, _ in missions), sum(pay) or None, max(pay, default=None)))
    L += ["### Missions and messages held, by kind", "", "Kinds are sorted out from the titles.", ""]
    L += table(["Kind", "Held", "Credits quoted", "Best single reward"], sorted(rows, key=lambda r: -r[1]))
    titles = Counter(t for t, _, _, _, _ in missions)
    L += ["### Titles held most often", ""] + table(["Title", "Held", "Kind"], [(t, n, kind(t)) for t, n in titles.most_common(20) if n > 1])
    L += ["### Twenty best paying", ""] + table(["Title", "Kind", "Reward", "Who and where", "Text"], sorted((x for x in missions if x[2]), key=lambda x: -x[2])[:20])
    L += fold(f"All {len(missions)} missions and messages",
              table(["Title", "Reward", "Who and where", "Text"], sorted(((t, r, who, k) for t, _, r, who, k in missions), key=lambda x: (x[0], x[2]))))
    L += fold(f"Mission texts ({len(key_of)})", table(["Key", "Text"], [(k, t.replace("|", "/")) for t, k in key_of.items()]))

    L += ["## Story and record", ""]
    L += table(["Counter", "Now", "Change since first save"], stats(m, first))
    L += ["### Other named contracts", ""] + table(["Title", "Text"], sorted({(t, k or "") for t, what, _, _, k in missions if what == "Other named contract"}))
    named = rebelgalaxy_stations.named
    L += ["### Station events", ""]
    L += table(["Location", "Event", "Target"], sorted(
        (rebelgalaxy_stations.station(location, m)[0], named("event", p["event"]), p["event_target"] or None)
        for location, p in m["places"].items() if named("event", p["event"])))

    L += ["## Days at stations", "", "The last visit stamp is read as such by inference.", ""]
    L += table(["Location", "Last visit, day", "Days ago"], [(rebelgalaxy_stations.station(location, m)[0], rebelgalaxy_stations.day(v), today - rebelgalaxy_stations.day(v)) for v, location in visited])

    L += ["## Stations", ""] + rebelgalaxy_stations.md(m, rebelgalaxy_stations.history([s for s, _ in saves]), key, faction)

    L += ["## World", ""] + rebelgalaxy_stations.trade(m)
    L += fold("Shop catalogue: what each kind of station can sell, before difficulty and rank limits", rebelgalaxy_stations.shops(m))
    with_fold = set(m["markets"]) | set(m["boards"])
    L += fold("Other locations", table(["Location", "Faction", "Government", "Economy", "Population", "Last visit, day", "Position"], [
        (location, faction(p["faction"]), named("government", p["government"]), named("economy", p["economy"]), p["population"],
         rebelgalaxy_stations.day(p["visited"]) if p["visited"] else None,
         ", ".join(f"{v:,.0f}" for v in p["position"])) for location, p in sorted(m["places"].items()) if location not in with_fold]))
    L += fold(f"Sectors recorded ({len(m['sectors'])})", [", ".join(sorted(m["sectors"])) or "none", ""])
    by_type = {}
    for name, what in m["stations"].items():
        by_type.setdefault(post(what.split(" / ")[-1]), []).append(name)
    L += fold(f"Stations by type ({len(m['stations'])})", table(["Type", "Count", "Names"], [
        (what, len(names), ", ".join(sorted(names))) for what, names in sorted(by_type.items(), key=lambda kv: -len(kv[1]))]))
    L += fold(f"Ships in the saved world ({sum(m['ships'].values()):,})", table(["Maker or faction", "Hull", "Ships"], fleet(m["ships"])))
    L += fold("Saved objects by faction", table(["Faction", "Objects"], [(faction(i), n) for i, n in m["factions"].most_common()]))
    L += fold("Rocks, mines and crates in the saved world", table(["Object", "Count"], m["objects"].most_common()))
    L += fold("Hull and shields of everything in the saved world",
              table(["Object", "Count", "Hull low", "Hull high", "Shield first (most)", "Shield second (most)"], sorted(
                  ((n, c, whole(lo), whole(hi), whole(a), whole(b)) for n, (c, lo, hi, a, b) in m["object_numbers"].items()), key=lambda r: -r[1])))
    L += ["## Appendix: unknown fields", ""] + fold("Every other field in the save", appendix(saves))
    return L


def everything(files):
    """The combined report: the newest file's state once, with history stitched over every save."""
    saves, failed = [], []
    for f in files:
        try:
            saves.append((read(f), mtime(f)))
        except (SaveError, OSError, ValueError, struct.error) as e:
            failed.append((base(f), str(e)[:160]))
    if not saves:
        raise SaveError("no readable save")
    newest = max(saves, key=lambda s: s[1])[0]
    saves.sort(key=lambda s: s[0]["clock"])
    L = md(newest, saves)
    if failed:
        L += ["## Not readable", ""] + table(["File", "Why"], failed)
    return "\n".join(L).rstrip() + "\n"


def row(m):
    return m["ship_name"], {"Class": m["ship"][1] if m["ship"] else None, "Credits": m["credits"],                             "Play time": duration(m["play_seconds"]), "Game day": rebelgalaxy_stations.day(m["clock"]), "Hours": round(m["play_seconds"] / 3600, 2),
                            "Tracked mission": m["tracked"], "Missions held": len(m["missions"]), "Sectors": len(m["sectors"]),
                            "Stations": len(m["stations"]), "Ships in world": sum(m["ships"].values())}


def seen(m):
    return {"Weapons": [w for w, _ in m["weapons"]], "Sectors": m["sectors"], "Stations": list(m["stations"])}


def current(files):
    """Publish only the career being played. Ship names change and repeat between careers, but each
    new game builds its own set of stations, so a save belongs if it shares most of the newest one's."""
    worlds = {}
    preload(files)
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
