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
    return {"game": g, "me": me, "units": units, "history": history, "turn": g.get("turns", 0),
            "cities": me.get("cities") or [], "techs": (me.get("tech") or {}).get("techsResearched") or [],
            "policies": [p for p in (me.get("policies") or {}).get("adoptedPolicies") or []],
            "rivals": [c["civName"] for c in civs if c is not me and c.get("civName") != "Barbarians"]}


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
    return L


def row(m):
    run = f"{m['me']['civName']}, game {hashlib.sha1(str(m['game'].get('gameId')).encode()).hexdigest()[:4]}"
    return run, {"Turn": m["turn"], "Cities": len(m["cities"]), "Technologies": len(m["techs"]),
                 "Units": sum(m["units"].values()), "Gold": m["me"].get("gold", 0), "Policies": len(m["policies"])}


def seen(m):
    return {"Cities": [c.get("name") for c in m["cities"]], "Technologies": m["techs"]}
