"""Anno 1404 / Anno 1404 Venice saves (.sww). Building and goods names come from db/anno1404.json."""
import collections, gc, json, re
from pathlib import Path

from lib import anno, anno_model as model
from lib.common import blob, bullets, duration, mtime, table

NAME = "Anno 1404"
SUFFIXES = (".sww",)
ROOTS = ("/mnt/*/Backup/Documents/Anno 1404/Savegames", "/mnt/*/Backup/Documents/ANNO 1404 Venice/Savegames",
         "~/Documents/Anno 1404/Savegames", "~/Documents/ANNO 1404 Venice/Savegames",
         "~/Games/Heroic/Prefixes/*/drive_c/users/*/Documents/Anno 1404*/Savegames",
         "~/Games/Heroic/Prefixes/*/drive_c/users/*/Documents/ANNO 1404*/Savegames")
NAMES = json.loads((Path(__file__).resolve().parent.parent / "db" / "anno1404.json").read_text())


def read(path):
    collecting = gc.isenabled()
    gc.disable()  # millions of small tuples; collection passes dominate the parse
    try:
        root = anno.tree(anno.rda(blob(path))["save.sww"])[0]
        return dict(file=Path(path).name, **model.extract(root))
    finally:
        if collecting:
            gc.enable()


def label(guid):
    return NAMES.get(str(guid), f"unnamed object {guid}")


def words(text):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(text).removeprefix("m_").replace("_", " "))


def good(m, i):
    return words(m["products"][i]) if 0 <= i < len(m["products"]) else f"goods {i}"


def me(m):
    return next((p for p in m["players"] if p["human"]), m["players"][0])


def who(m, i):
    return next((p["name"] for p in m["players"] if p["id"] == i), f"player {i}")


def place(m, island, player):
    isl = m["islands"].get(island)
    if not isl:
        return f"island {island}"
    return isl["cities"].get(player) or f"{isl['level']} (#{island})"


def total_people(m, player):
    out = collections.Counter()
    for isl in m["islands"].values():
        out.update(isl["people"].get(player, {}))
    return out


def settled(m, player):
    return [i for i in m["islands"].values() if player in i["stores"] or player in i["people"]]


def world_md(m):
    mine = me(m)
    people = total_people(m, mine["id"])
    L = ["## At a glance", ""] + bullets([
        ("Edition", "Venice" if m["venice"] else "base game"), ("Game version", m["version"]),
        ("Time played", duration(m["played"])), ("Player", mine["name"]), ("Gold", int(mine["gold"])),
        ("Honour (second resource counter)", int(mine["honour"])), ("Third resource counter", int(mine["third"])),
        ("Inhabitants", sum(people.values())), ("Islands settled", len(settled(m, mine["id"]))),
        ("Highest city status", mine["city"]), ("Ships", sum(s["owner"] == mine["id"] for s in m["ships"])),
        ("Goods discovered", len(m["known"]))])
    L += ["## World settings", "", "Values are the game's own option numbers.", ""]
    L += table(["Setting", "Value"], [(words(k), v) for k, v in m["settings"]])
    L += ["## Players", ""]
    L += table(["#", "Name", "Kind", "Gold", "Honour", "Inhabitants", "Ships", "Kills", "Their reputation of you"],
               [(p["id"], p["name"], p["type"], int(p["gold"]), int(p["honour"]), sum(total_people(m, p["id"]).values()),
                 sum(s["owner"] == p["id"] for s in m["ships"]), p["kills"],
                 p["reputation"][mine["id"]] if p["id"] != mine["id"] and mine["id"] < len(p["reputation"]) else "")
                for p in m["players"]])
    return L


def people_md(m):
    mine = me(m)["id"]
    order = [lv for lv in model.LEVELS if total_people(m, mine)[lv]]
    L = ["## Population", ""]
    L += table(["Level", "Inhabitants"], [(words(lv), total_people(m, mine)[lv]) for lv in order])
    L += table(["City", *map(words, order), "Total"],
               [(place(m, i["id"], mine), *[i["people"][mine].get(lv, 0) for lv in order], sum(i["people"][mine].values()))
                for i in m["islands"].values() if mine in i["people"]])
    L += ["## Taxes, morale and supply", "", "Raw game values per city and level (100 is the standard tax).", ""]
    L += table(["City", "Level", "Tax", "Morale", "Goods supply"],
               [(place(m, i["id"], mine), words(lv), i["tax"].get(mine, {}).get(lv), i["morale"].get(mine, {}).get(lv),
                 i["supply"].get(mine, {}).get(lv)) for i in m["islands"].values() for lv in i["people"].get(mine, {})])
    L += ["## Needs of your houses", "", "Average supply of each need, in percent.", ""]
    L += table(["House", "Need", "Houses", "Average", "Lowest"],
               [(label(g), words(n), len(v), round(sum(v) / len(v)), min(v))
                for (o, g, n), v in sorted(m["needs"].items()) if o == mine])
    return L


def economy_md(m):
    mine = me(m)["id"]
    stores = [(i, *i["stores"][mine]) for i in m["islands"].values() if mine in i["stores"]]
    goods = sorted({g for _, _, stock in stores for g, _ in stock})
    L = ["## Warehouses", "", "Capacity is the storage buildings' bonus plus the 20 t every warehouse holds.", ""]
    L += table(["City", "Capacity per good (t)", "Goods stored", "Tonnes stored", "Upkeep buildings (inferred scale)", "Upkeep military", "Upkeep ships"],
               [(place(m, i["id"], mine), int(cap), len(stock), round(sum(a for _, a in stock), 1),
                 *[i["upkeep"].get(mine, {}).get(k, 0) for k in ("Building", "Military", "Ship")])
                for i, cap, stock in stores])
    totals = {g: sum(dict(stock).get(g, 0) for _, _, stock in stores) for g in goods}
    L += ["## Stock by city (tonnes)", ""]
    L += table(["Goods", "Total", *[place(m, i["id"], mine) for i, _, _ in stores]],
               [(good(m, g), round(totals[g], 1), *[round(dict(stock).get(g, 0), 1) for _, _, stock in stores])
                for g in sorted(goods, key=lambda g: -totals[g])])
    L += ["## Production", ""]
    L += table(["Building", "Count", "Average productivity %", "Finished goods waiting (t)", "Raw goods waiting (t)"],
               [(label(g), c, round(sum(p) / len(p)) if p else "", round(o_, 1), round(i_, 1))
                for (o, g), (c, p, o_, i_) in sorted(m["works"].items(), key=lambda kv: label(kv[0][1])) if o == mine])
    return L


def buildings_md(m):
    mine = me(m)["id"]
    named = collections.Counter()
    other = 0
    for (owner, island, guid), n in m["buildings"].items():
        if owner != mine:
            continue
        if str(guid) in NAMES:
            named[island, guid] += n
        else:
            other += n
    total = collections.Counter()
    for (_, guid), n in named.items():
        total[guid] += n
    L = ["## Buildings", ""] + bullets([("Named buildings", sum(total.values())), ("Building types", len(total)),
                                       ("Other objects (roads, walls, ornaments, fields)", other)])
    L += table(["Building", "Count"], [(label(g), n) for g, n in total.most_common()])
    for island in sorted({i for i, _ in named}):
        L += [f"### {place(m, island, mine)}", ""]
        L += table(["Building", "Count"], sorted(((label(g), n) for (i, g), n in named.items() if i == island),
                                                 key=lambda r: (-r[1], r[0])))
    return L


def fleet_md(m):
    mine = me(m)
    L = ["## Fleet", ""]
    L += table(["Ship", "Type (number when unnamed)", "Hit points", "Position", "Trade route", "Running", "Cargo"],
               [(s["name"] or "(unnamed)", NAMES.get(str(s["guid"]), s["guid"]), s["hp"], s["at"],
                 mine["routes"][s["route"]][0] if 0 <= s["route"] < len(mine["routes"]) else "", s["active"],
                 ", ".join(f"{a} t {good(m, g)}" for g, a in s["cargo"]))
                for s in m["ships"] if s["owner"] == mine["id"]])
    L += ["## Military units", ""] + table(["Unit", "Count"], [(label(g), n) for (o, g), n in m["military"].most_common()
                                                            if o == mine["id"]])
    L += [f"## Trade routes ({len(mine['routes'])})", "",
          "Load and unload come from the game's direction code (-1 and 1), read against the trade log.", ""]
    for name, stops in mine["routes"]:
        L += [f"### {name or '(unnamed)'}", ""]
        L += table(["Stop", "Owner", "Goods", "Action", "Tonnes"],
                   [(place(m, i, p), who(m, p), good(m, g), dict([(-1, "load"), (1, "unload")]).get(t, t), q)
                    for i, p, wares in stops for g, t, q in wares])
    log = collections.defaultdict(lambda: [0, 0, 0])
    for isl in m["islands"].values():
        for owner, partner, g, amount, gold in isl["trades"]:
            if mine["id"] in (owner, partner):
                e = log[isl["id"], owner, partner, g]
                e[0] += 1
                e[1] += amount
                e[2] += gold
    L += ["## Trade log", "", "Recent trades still held by the warehouses. Tonnes are positive for goods coming in, gold is as booked there.", ""]
    L += table(["Warehouse", "Booked by", "Partner", "Goods", "Trades", "Tonnes", "Gold"],
               [(place(m, i, o), who(m, o), who(m, p), good(m, g), *v) for (i, o, p, g), v in sorted(log.items())])
    return L


def statistic(m, measure, subject, value):
    """Goods counts are in thousandths of a tonne; subjects above 500 are object GUIDs."""
    goods = "Product" in str(measure) or "Cargo" in str(measure)
    if goods:
        value = f"{value / 1000:,.1f} t"
    what = good(m, subject) if goods and subject > 0 else label(subject) if subject >= 500 else (subject or "")
    return words(measure), str(what), value


def progress_md(m):
    mine = me(m)
    L = ["## Quests", ""] + bullets([("Quests in the world", sum(m["quests"].values()))])
    states = collections.Counter()
    for (state, _), n in m["quests"].items():
        states[state] += n
    L += table(["State code", "Quests"], sorted(states.items(), key=str))
    L += table(["Mission type", "Started", "Solved"],
               [(words(k), v, dict(mine["solved"]).get(k, 0)) for k, v in mine["started"]])
    L += ["## Counters", ""] + table(["Counter", "Value"], [(words(k), v) for k, v in mine["counters"]])
    for kind, rows in mine["stats"].items():
        L += [f"## Statistics: {words(kind)}", ""]
        L += table(["Measure", "Subject", "Value"], [statistic(m, *row) for row in rows])
    if mine["items"]:
        L += ["## Items used", "", ", ".join(str(i) for i in mine["items"]), ""]
    return L


def islands_md(m):
    L = [f"## Islands ({len(m['islands'])})", "",
         "Fertilities are the game's own type numbers (the save holds no names for them).", ""]
    L += table(["#", "Layout", "Region", "Size", "Fertility types", "Cities"],
               [(i["id"], i["level"], "south (Orient)" if i["south"] else "north (Occident)", i["size"],
                 ", ".join(str(f[0]) + (f" (native {f[1]})" if len(f) > 1 and f[1] else "") for f in i["fertility"] if f),
                 ", ".join(f"{name} ({who(m, p)})" for p, name in sorted(i["cities"].items())))
                for i in m["islands"].values()])
    return L


def md(m):
    L = [f"# Anno 1404 save: {m['file']}", ""]
    for part in (world_md, people_md, economy_md, buildings_md, fleet_md, progress_md, islands_md):
        L += part(m)
    return L + ["## Not decoded", "", "Terrain, building coordinates, walking units and computer opponent planning are not listed.", ""]


def world_name(m):
    world = "campaign" if m["game_id"] == "0" else f"world {m['game_id']}"
    return f"{me(m)['name']}, {world}" + (" (Venice)" if m["venice"] else "")


def row(m):
    mine = me(m)
    people = total_people(m, mine["id"])
    cols = {"Played": duration(m["played"]), "Gold": int(mine["gold"]), "Honour": int(mine["honour"]),
            "Inhabitants": sum(people.values()), "Islands": len(settled(m, mine["id"])),
            "Ships": sum(s["owner"] == mine["id"] for s in m["ships"]),
            "Buildings": sum(n for (o, _, g), n in m["buildings"].items() if o == mine["id"] and str(g) in NAMES)}
    cols.update({words(lv): people[lv] for lv in model.LEVELS[:9]})
    return world_name(m), cols


def seen(m):
    mine = me(m)["id"]
    return dict([
        ("Cities", [place(m, i["id"], mine) for i in settled(m, mine)]),
        ("Building types", [label(g) for (o, _, g) in m["buildings"] if o == mine and str(g) in NAMES]),
        ("Population levels", [words(lv) for lv in total_people(m, mine)])])


def latest(files):
    """Newest save of each world."""
    newest = {}
    for f in sorted(files, key=mtime):
        world = model.one(anno.tree(anno.rda(blob(f))["save.sww"])[0], "WorldConfig", [])
        newest[model.one(world, "gameId")] = f
    return list(newest.values())
