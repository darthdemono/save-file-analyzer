"""Cell to Singularity (savedGames.gd): a .NET BinaryFormatter stream, read by lib/nrbf.py.
The .restore file next to it is the game's own older copy."""
import re
from datetime import datetime

from lib import nrbf
from lib.common import SaveError, blob, bullets, duration, n, table
from lib.common import find as files

NAME = "Cell to Singularity"
SUFFIXES = (".gd", ".gd.restore")
_PKG = "com.computerlunch.evolution"
ROOTS = (f"/mnt/*/Backup/Android/{_PKG}", f"~/Android/data/{_PKG}/files", "/mnt/*/Backup/Android/play-cloud/Cell to Singularity")
TREES = (("Main tree", "mainItems", "mainRanks"), ("Mesozoic valley", "dinoItems", "dinoRanks"),
         ("The beyond", "beyondItems", "beyondRanks"), ("Events", "eventItems", "eventRanks"))


def find(roots):
    """Every .gd that is a .NET stream: the game keeps several copies, and .gd alone is also a script suffix."""
    return [f for f in files(roots, SUFFIXES) if blob(f)[:5] == b"\0\x01\0\0\0"]


def number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def big(v):
    x = number(v)
    return None if x is None else n(int(x)) if abs(x) < 1e12 else f"{x:.3g}"


def words(key):
    return key.replace("_", " ").strip().capitalize()


def read(path):
    save = nrbf.load(blob(path))
    if not isinstance(save, dict) or "customVars" not in save:
        raise SaveError("not a Cell to Singularity save")
    v = save["customVars"]
    trees = []
    for name, items, ranks in TREES:
        owned = save.get(items) or {}
        missions = [m for r in save.get(ranks) or [] for m in r.get("missions") or []]
        levels = [(i + 1, sum(1 for m in r.get("missions") or [] if m.get("complete")), len(r.get("missions") or []))
                  for i, r in enumerate(save.get(ranks) or [])]
        trees.append({"ranks": levels, "name": name, "owned": sorted(k for k, i in owned.items() if i and i.get("owned")), "items": len(owned),
                      "missions": sum(1 for m in missions if m.get("complete")), "of": len(missions)})
    on = lambda prefix: sorted(k[len(prefix):] for k, x in v.items() if k.startswith(prefix) and len(k) > len(prefix) and number(x))
    try:
        played = datetime.strptime(v.get("PlayDate", ""), "%m/%d/%Y %H:%M:%S").strftime("%d-%m-%Y %H:%M")
    except ValueError:
        played = None
    return {"vars": v, "trees": trees, "played": played, "milestones": on("stat_"), "achievements": on("achievement_"),
            "upgrades": sum(1 for u in (save.get("metaVars") or {}).values() if u and u.get("owned")),
            "seconds": int(number(v.get("totalTimePlayed")) or 0), "ascensions": int(number(v.get("rebootConvAscensions")) or 0)}


def md(m):
    v = m["vars"]
    L = [f"# {NAME}", "", "## At a glance", ""]
    L += bullets([("Last played", m["played"]), ("Play time", duration(m["seconds"])), ("Save version", v.get("saveVersion")),
                  ("Offline time", duration(int(number(v.get("offlineTime")) or 0))), ("Ascensions", m["ascensions"]), ("Prestige", big(v.get("prestige"))), ("Lifetime total", big(v.get("statTotal"))),
                  ("Lifetime ideas", big(v.get("statTotalIdeas"))), ("Upgrades bought", m["upgrades"]),
                  ("Milestones reached", len(m["milestones"])), ("Achievements", len(m["achievements"]))])
    L += ["## Trees", ""] + table(["Tree", "Nodes owned", "Missions done"],
                                  [(t["name"], f"{len(t['owned'])} of {t['items']}", f"{t['missions']} of {t['of']}") for t in m["trees"]])
    for title, names in (("Milestones reached", m["milestones"]), ("Achievements", m["achievements"])):
        if names:
            L += [f"## {title}", "", ", ".join(map(words, names)), ""]
    for t in m["trees"]:
        if t["owned"]:
            L += [f"## Owned: {t['name']}", "", "<details>", f"<summary>{len(t['owned'])} nodes</summary>", "",
                  ", ".join(map(words, t["owned"])), "", "</details>", ""]
    for t in m["trees"]:
        done = [(i, d, of) for i, d, of in t["ranks"] if d]
        if done and len(t["ranks"]) > 1:
            L += [f"## Mission ranks: {t['name']}", ""] + table(["Rank", "Done", "Missions"], done)
    counters = [(k, big(x)) for k, x in sorted(v.items()) if k.startswith("a_") and number(x)]
    if counters:
        L += ["## Upgrade entries", "", "Every non-zero a_ entry, under the save's own names.", "", "<details>",
              f"<summary>{len(counters)} entries</summary>", "", *table(["Entry", "Value"], counters), "</details>", ""]
    banks = [(k, big(x)) for k, x in sorted(v.items()) if re.match(r"(beyond_)?bank", k) and number(x)]
    if banks:
        L += ["## Balances", "", "Under the save's own names; which currency each one is has not been checked.", ""]
        L += table(["Entry", "Amount"], banks)
    L += ["## Not decoded", "", "Display names of nodes (the save holds ids), timers, shop and offer state.", ""]
    return L


def row(m):
    cols = {"Play minutes": m["seconds"] // 60, "Ascensions": m["ascensions"], "Upgrades": m["upgrades"],
            "Milestones": len(m["milestones"])}
    cols.update({f"{t['name']} nodes": len(t["owned"]) for t in m["trees"]})
    return "Progress", cols


def seen(m):
    return {"Milestones": [words(x) for x in m["milestones"]], "Achievements": [words(x) for x in m["achievements"]]}
