"""Unciv: the game's JSON, plain or gzip + base64."""
import base64, hashlib, json, re, zlib
from collections import Counter

from lib.common import SaveError, blob, bullets, table
from lib.common import find as files

NAME = "Unciv"
SUFFIXES = ("",)  # saves have no extension
ROOTS = ("/mnt/*/Backup/Android/com.unciv.app/SaveFiles", "~/.local/share/Unciv/SaveFiles",
         "~/.var/app/io.github.yairm210.unciv/data/Unciv/SaveFiles")
LIMIT = 200_000_000
# RankingType.idForSerialization in the game's source
RANKS = {"S": "Score", "N": "Population", "C": "Growth", "P": "Production", "G": "Gold", "T": "Territory", "F": "Force",
         "H": "Happiness", "W": "Technologies", "A": "Culture", "E": "Tiles explored"}


def text(path):
    raw = blob(path).strip()
    if raw.startswith(b"H4sI"):
        try:
            raw = zlib.decompressobj(31).decompress(base64.b64decode(raw), LIMIT)
        except (ValueError, zlib.error) as e:
            raise SaveError(f"damaged compressed save: {e}")
    return raw


def find(roots):
    out = []
    for f in files(roots, SUFFIXES):
        try:
            if b'"civilizations"' in text(f):
                out.append(f)
        except (SaveError, OSError):
            continue
    return out


def read(path):
    try:
        g = json.loads(text(path))
        civs = g["civilizations"]
        me = next(c for c in civs if c.get("playerType") == "Human")
    except (ValueError, KeyError, TypeError, StopIteration) as e:
        raise SaveError(f"not an Unciv save: {e!r}")
    units = Counter(u["name"] for t in g.get("tileMap", {}).get("tileList", []) for k in ("militaryUnit", "civilianUnit", "airUnits")
                    for u in (t.get(k) if isinstance(t.get(k), list) else [t[k]] if k in t else []) if u.get("owner") == me["civName"])
    history = {int(turn): {RANKS.get(k, k): int(v) for k, v in re.findall(r"([A-Z])(-?\d+)", line)}
               for turn, line in (me.get("statsHistory") or {}).items()}
    return {"game": g, "me": me, "units": units, "history": history, "detail": detail(g, me), "turn": g.get("turns", 0),
            "cities": me.get("cities") or [], "techs": (me.get("tech") or {}).get("techsResearched") or [],
            "policies": [p for p in (me.get("policies") or {}).get("adoptedPolicies") or []],
            "rivals": [c["civName"] for c in civs if c is not me and c.get("civName") != "Barbarians"]}


def xy(p):
    return (p.get("x", 0), p.get("y", 0))


def on_tile(t):
    for k in ("militaryUnit", "civilianUnit", "airUnits"):
        u = t.get(k)
        yield from u if isinstance(u, list) else [u] if u else []


def land(t):
    return " + ".join([t.get("baseTerrain", "?"), *t.get("terrainFeatures", []), *([t["naturalWonder"]] if t.get("naturalWonder") else [])])


def detail(g, me):
    """Tables worked out from the map and the civilisation's own records."""
    civ = me["civName"]
    tiles = (g.get("tileMap") or {}).get("tileList") or []
    at = {xy(t.get("position") or {}): t for t in tiles}
    known = [t for t in tiles if civ in (t.get("exploredBy") or [])]
    units = []
    for t in tiles:
        for u in on_tile(t):
            where = xy(t.get("position") or {})
            promos = u.get("promotions") or {}
            units.append((u.get("owner"), u.get("name"), u.get("id"), f"{where[0]}, {where[1]}", land(t), u.get("health", 100),
                          promos.get("XP"), ", ".join(promos.get("promotions") or []), u.get("currentMovement"), u.get("action")))
    cities = []
    for c in me.get("cities") or []:
        build = c.get("cityConstructions") or {}
        pop = c.get("population") or {}
        own = [at[xy(p)] for p in c.get("tiles") or [] if xy(p) in at]
        cities.append({
            "name": c.get("name"), "facts": [
                ("Position", "{}, {}".format(*xy(c.get("location") or {}))), ("Acquired on turn", c.get("turnAcquired")),
                ("Founded by", c.get("foundingCiv")), ("Original capital", c.get("isOriginalCapital")),
                ("Connected to the capital", c.get("connectedToCapitalStatus")), ("Health", c.get("health")),
                ("Food stored", pop.get("foodStored")), ("Culture stored", (c.get("expansion") or {}).get("cultureStored")),
                ("Tiles worked", len(c.get("workedTiles") or [])),
                ("Production stored", ", ".join(f"{k} {v}" for k, v in (build.get("inProgressConstructions") or {}).items())),
                ("Build queue", ", ".join(build.get("constructionQueue") or []))],
            "tiles": [(f"{xy(t.get('position') or {})[0]}, {xy(t.get('position') or {})[1]}", land(t), t.get("resource"),
                       t.get("resourceAmount"), t.get("improvement"), t.get("roadStatus"),
                       "yes" if xy(t.get("position") or {}) in {xy(p) for p in c.get("workedTiles") or []} else None) for t in own]})
    camps = [xy(e.get("position") or {}) for e in (g.get("barbarians") or {}).get("encampments") or []]
    notes = [(n.get("turn"), x.get("category"), re.sub(r"[\[\]{}]", "", x.get("text", "")))
             for n in me.get("notificationsLog") or [] for x in n.get("notifications") or []]
    return {"units": units, "cities": cities, "notes": notes, "map": len(tiles), "explored": len(known),
            "terrain": Counter(land(t) for t in known), "resources": Counter(t["resource"] for t in known if t.get("resource")),
            "wonders": [(t["naturalWonder"], "{}, {}".format(*xy(t.get("position") or {}))) for t in known if t.get("naturalWonder")],
            "camps": [f"{x}, {y}" for x, y in camps if civ in (at.get((x, y), {}).get("exploredBy") or [])]}


def empire(me):
    tech, policy = me.get("tech") or {}, me.get("policies") or {}
    great, golden = me.get("greatPeople") or {}, me.get("goldenAges") or {}
    out = [("Golden age happiness stored", golden.get("storedHappiness")), ("Golden ages had", golden.get("numberOfGoldenAges")),
           ("Golden age turns left", golden.get("turnsLeftForCurrentGoldenAge")), ("Culture stored for policies", policy.get("storedCulture")),
           ("Science, last 8 turns", ", ".join(map(str, tech.get("scienceOfLast8Turns") or []))),
           ("Culture, last 8 turns", ", ".join(map(str, policy.get("cultureOfLast8Turns") or []))),
           ("Research queue", ", ".join(tech.get("techsToResearch") or [])), ("Cities founded or taken", me.get("citiesCreated"))]
    out += [(f"{k} points", v) for k, v in (great.get("greatPersonPointsCounter") or {}).items()]
    out += [(f"{k}: next at", v) for k, v in (great.get("pointsForNextGreatGeneralCounter") or {}).items()]
    return out


def deep(m):
    d, me = m["detail"], m["me"]
    L = ["## Empire", ""] + bullets(empire(me))
    for c in d["cities"]:
        L += [f"## City: {c['name']}", ""] + bullets(c["facts"])
        L += table(["Tile", "Terrain", "Resource", "Amount", "Improvement", "Road", "Worked"], c["tiles"])
    L += ["## Every unit on the map", ""]
    L += table(["Owner", "Unit", "Id", "Position", "Terrain", "Health", "XP", "Promotions", "Movement left", "Orders"],
               sorted(d["units"], key=lambda r: (r[0] != me["civName"], str(r[0]), str(r[1]))))
    L += ["## Explored map", ""] + bullets([("Tiles explored", d["explored"]), ("Tiles on the map", d["map"]),
                                             ("Barbarian camps seen", "; ".join(d["camps"]))])
    L += table(["Terrain", "Tiles"], d["terrain"].most_common()) + table(["Resource", "Tiles"], d["resources"].most_common())
    L += table(["Natural wonder", "Position"], d["wonders"])
    if me.get("proximity"):
        L += ["## Distance to other civilisations", ""] + table(["Civilisation", "Proximity"], sorted(me["proximity"].items()))
    if d["notes"]:
        L += ["## Notifications", ""] + table(["Turn", "Category", "Message"], d["notes"])
    return L


def md(m):
    g, me = m["game"], m["me"]
    params, world = g.get("gameParameters") or {}, (g.get("tileMap") or {}).get("mapParameters") or {}
    size = world.get("mapSize") or {}
    L = [f"# {NAME}: {me['civName']}, turn {m['turn']}", "", "## At a glance", ""]
    L += bullets([("Civilisation", me["civName"]), ("Turn", m["turn"]), ("Difficulty", g.get("difficulty")),
                  ("Game speed", params.get("speed")), ("Map", size.get("name")), ("Gold", me.get("gold", 0)),
                  ("Cities", len(m["cities"])), ("Units", sum(m["units"].values())), ("Technologies", len(m["techs"])),
                  ("Policies", len(m["policies"])), ("Victory types", ", ".join(params.get("victoryTypes") or [])),
                  ("Game made with", (world.get("createdWithVersion") or None))])
    if m["cities"]:
        rows = []
        for c in m["cities"]:
            b = c.get("cityConstructions") or {}
            rows.append((c.get("name"), (c.get("population") or {}).get("population", 1), len(c.get("tiles") or []),
                         ", ".join(b.get("builtBuildings") or []), ", ".join((b.get("constructionQueue") or [])[:3])))
        L += ["## Cities", ""] + table(["City", "Population", "Tiles", "Buildings", "Building next"], rows)
    if m["units"]:
        L += ["## Units", ""] + table(["Unit", "Count"], sorted(m["units"].items()))
    research = (me.get("tech") or {}).get("techsInProgress") or {}
    L += ["## Research", "", "Researched: " + (", ".join(m["techs"]) or "none"), ""]
    if research:
        L += table(["In progress", "Science so far"], research.items())
    if m["policies"]:
        L += ["## Policies", "", ", ".join(m["policies"]), ""]
    if m["history"]:
        turns = sorted(m["history"])
        head = list(dict.fromkeys(k for t in turns for k in m["history"][t]))
        L += ["## Ranking history", ""] + table(["Turn", *head], [[t, *[m["history"][t].get(h) for h in head]] for t in turns])
    if m["rivals"]:
        L += ["## Others in this game", "", ", ".join(m["rivals"]), ""]
    return L + deep(m)


def row(m):
    run = f"{m['me']['civName']}, game {hashlib.sha1(str(m['game'].get('gameId')).encode()).hexdigest()[:4]}"
    return run, {"Turn": m["turn"], "Cities": len(m["cities"]), "Technologies": len(m["techs"]),
                 "Units": sum(m["units"].values()), "Gold": m["me"].get("gold", 0), "Policies": len(m["policies"])}


def seen(m):
    return {"Cities": [c.get("name") for c in m["cities"]], "Technologies": m["techs"]}
