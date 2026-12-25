"""One Civilization VI save as a plain (JSON-able) model: header settings plus the decoded game state."""
import json
import os
import re
import time
import zlib
from collections import Counter

from lib import civ6_detail as cd
from lib import civ6_entries
from lib import civ6_state as cs
from lib.common import SaveError, blob, mtime

FIELDS = {"leader": "5f5ecde8", "civ": "2f5c5e9d", "level": "beab55ca", "kind": "95b942ce", "alive": "a6dfa762"}
START_ERA = "eb6d94b3"  # GAME_START_ERA, a type hash
YIELDS = (("Score", "SCOREPERTURN"), ("Science per turn", "SCIENCEPERTURN"), ("Culture per turn", "CULTURE"),
          ("Faith per turn", "FAITHPERTURN"), ("Gold balance", "TOTALGOLD"), ("Era score", "ERASCORE"))
EVENTS = (("Cities founded", "TOTALCITIESBUILT"), ("Cities captured", "TOTALCITIESCAPTURED"), ("Cities lost", "TOTALCITIESLOST"),
          ("Districts built", "TOTALDISTRICTSBUILT"), ("Buildings built", "TOTALBUILDINGSBUILT"), ("Wonders built", "TOTALWONDERSBUILT"),
          ("Great people", "GREATPEOPLEEARNED"), ("Governors", "GOVERNORS"), ("Pantheons", "TOTALPANTHEONSFOUNDED"),
          ("Religions", "TOTALRELIGIONSFOUNDED"), ("Wars declared", "TOTALWARSDECLARED"), ("Wars declared on them", "TOTALWARSAGAINSTPLAYER"),
          ("Combats", "TOTALCOMBATS"), ("Enemy units destroyed", "TOTALUNITSDESTROYED"), ("Own units lost", "TOTALPLAYERUNITSDESTROYED"))
NOISE = re.compile(r"BATTLE_FOUGHT|SHIP_SUNK|UNIT_KILLED|GAME_ERA_STARTED|UNIT_HIGH_LEVEL|BARBARIAN_CAMP|GOODY_HUT|PLAYER_MET")
LAND = {"GRASS": ".", "PLAINS": ",", "DESERT": ":", "TUNDRA": ";", "SNOW": "*"}


def pretty(token):
    text = re.sub(r"^(LOC_)?(LEADER_MINOR_CIV|LEADER|CIVILIZATION_LEVEL|CIVILIZATION|DIFFICULTY|GAMESPEED|MAPSIZE|RULESET|ERA|AGENDA|CITY_NAME)_", "", str(token or ""))
    return re.sub(r"_STK$|_NAME$", "", text).replace("_", " ").title()


def known(token):
    """The game's English name where the table has it, otherwise the identifier made readable."""
    return cs.DB["names"].get(token) or pretty(token)


def names(tokens):
    return [cs.name(t) for t in tokens]


def _title(value):
    try:
        key, texts = next(iter(json.loads(value).items()))
    except (ValueError, TypeError, StopIteration, AttributeError):
        return str(value)
    text = next((t["text"] for t in texts if t.get("locale") == "en_US"), None)
    if text:
        return text
    words = re.sub(r"^(LOC_)?(MOD_)?|(_MOD)?_TITLE$", "", key).replace("_", " ").title()
    return re.sub(r"'S\b", "'s", words).replace("Ui ", "UI ")


def _header(data):
    entries, state_at = civ6_entries.header(data)
    first, players, current, mods = {}, {}, None, {}
    for marker, _, value in entries:
        key = marker.hex()
        first.setdefault(key, value)
        if key == "2f52961a":  # player id: starts a player record
            current = players.setdefault(value, {})
        elif current is not None:
            for field, code in FIELDS.items():
                if key == code and value is not None:
                    current.setdefault(field, value)
        if key in ("5cae2784", "bb5e3088", "447fd4fe", "c8d18c1b") and isinstance(value, list):
            for block in value:
                fields = {m.hex(): v for m, _, v in block}
                if fields.get("545fc404"):
                    mods[fields["545fc404"]] = _title(fields.get("72e13430"))
    if "9d2ce6bd" not in first:
        raise SaveError("no turn number in the header")
    return first, players, sorted(mods.values()), state_at


def read(path):
    data = blob(path)
    first, slots, mods, state_at = _header(data)
    if state_at is None:
        raise SaveError("no compressed game state")
    try:
        state = civ6_entries.game_state(data, state_at)
    except zlib.error as e:
        raise SaveError(f"game state does not decompress: {e}") from e
    turns, turn = cs.turn_table(state), first["9d2ce6bd"]
    era = cs.TYPES.get(first.get(START_ERA))
    m = {
        "file": os.path.basename(path), "year": time.strftime("%Y", time.localtime(mtime(path))),
        "saveName": first.get("b0134c1e"), "gameName": first.get("3edccacf"), "turn": turn,
        "leader": known(first.get("a1b2b76b")), "civ": known(first.get("bbe49aaf")), "difficulty": pretty(first.get("a816b47f")),
        "speed": pretty(first.get("99b0d905")), "mapSize": pretty(first.get("405c830b")),
        "map": str(first.get("5a87d863") or "").removesuffix(".lua").replace("_", " "), "ruleset": pretty(first.get("de2559c4")),
        "startEra": pretty(era[1]) if era else None, "gameVersion": first.get("da45053a"), "platform": first.get("f9376f30"),
        "mods": mods, "bytes": len(data),
    }
    grid = cs.tiles(state, first.get("405c830b"))
    units, width, height = [], 0, 0
    if grid:
        width, height, grid = grid
        units = cs.units(state, width, height)
    fielded = {u["owner"] for u in units}  # on turn 1 only the first player has a turn on record
    civs = {}
    for pid, slot in sorted(slots.items()):
        if slot.get("civ") and 0 <= pid < 62 and (turns[pid] >= 0 or slot.get("kind") == 3 or pid in fielded):
            civs[pid] = {"id": pid, "civ": known(slot["civ"]), "leader": known(slot.get("leader")), "level": pretty(slot.get("level")),
                         "major": slot.get("level") == "CIVILIZATION_LEVEL_FULL_CIV", "human": slot.get("kind") == 3}
    for pid, label in ((cs.FREE_CITIES, "Free Cities"), (cs.BARBARIANS, "Barbarians")):
        civs[pid] = {"id": pid, "civ": label, "leader": "", "level": label, "major": False, "human": False}
    me = m["me"] = next((p for p, c in civs.items() if c["human"]), 0)

    rows_of, research = cs.row_order(state), cs.players(state, turns, units)
    cities = cs.cities(state, width, height, grid) if grid else []
    tail = max((p["span"][0] for p in research.values()), default=0)  # the moment ledger follows the player objects
    moments, trusted = cs.moments(state, turn, width, height, rows_of, tail)
    stats = cs.statistics(state, turn)

    events = {key: Counter() for _, key in EVENTS}
    for _, key in EVENTS:
        for pid, _, value in stats.get(key, ()):
            events[key][pid] += value
    series = {}
    for label, key in YIELDS:
        for pid, t, value in stats.get(key, ()):
            series.setdefault(pid, {}).setdefault(label, {})[t] = round(value, 1)
    owned = Counter(t[4] for t in grid or ())
    for pid, c in civs.items():
        mine = [x for x in cities if x["owner"] == pid]
        c["cities"], c["population"], c["tiles"] = len(mine), sum(x["population"] for x in mine), owned[pid]
        c["units"] = dict(Counter(cs.name(u["type"]) for u in units if u["owner"] == pid).most_common())
        p = research.get(pid, {})
        for key in ("techs", "civics", "boosted_techs", "boosted_civics", "policies", "policies_ever", "governments"):
            c[key] = names(t for t in p.get(key, []) if t[0] != "?")
        for key in ("tech_progress", "civic_progress"):
            c[key] = {cs.name(t): round(v) for t, v in p.get(key, {}).items() if t[0] != "?"}
        c["trained"] = {cs.name(t): v for t, v in p.get("units_trained", {}).items() if t[0] != "?"}
        c["gold"], c["gpt"] = p.get("gold"), p.get("gold_per_turn")
        c["now"] = {label: by_turn[max(by_turn)] for label, by_turn in series.get(pid, {}).items()}
        c["events"] = {label: int(events[key][pid]) for label, key in EVENTS}
    for pid, c in civs.items():
        if c["level"] == "City State" and pid in research:  # envoys a city-state has received, per major
            c["envoys"] = {str(k): v for k, v in cs.diplomacy(state, *research[pid]["span"])[1].items()}
    m["civs"] = [civs[p] for p in sorted(civs)]
    m["hasResearch"] = bool(research)
    named = lambda kind: names(t for t in rows_of[kind] if t[0] != "?")  # "?": added by a mod, no name
    m["totals"] = {"techs": named("TECHNOLOGY"), "civics": named("CIVIC"), "governments": named("GOVERNMENT"),
                   "wonders": names(b for b in rows_of["BUILDING"] if b in cs.DB["wonders"])}
    order = {b: i for i, b in enumerate(rows_of["BUILDING"])}  # the game's own list order, roughly by era
    m["cities"] = [{**{k: c[k] for k in ("name", "owner", "founder", "population", "x", "y")},
                    "buildings": names(sorted((b for b in c["buildings"] if b not in cs.DB["wonders"]), key=order.get)),
                    "wonders": names(sorted(c["wonders"], key=order.get)),
                    "unfinished": names(sorted(c["unfinished"], key=order.get))} for c in cities]
    _details(m, state, turn, width, height, cities, units, research, civs)
    m["history"] = {str(p): series[p] for p, c in civs.items() if c["major"] and p in series}
    m["moments"] = [{"turn": x["turn"], "type": x["type"], "title": known(x["type"]).removeprefix("Moment "), "player": x["player"],
                     "city": cs.name(x["city"]) if x["city"] else "",
                     "detail": ", ".join([cs.name(v) for v in x["subjects"].values()] + [civs[p]["civ"] for p in x["players"] if p in civs]),
                     "subjects": {k: cs.name(v) for k, v in x["subjects"].items()}, "noise": bool(NOISE.search(x["type"]))}
                    for x in moments]
    m["momentNamesTrusted"] = trusted
    m["wars"] = cs.wars(state, turn)
    relations, envoys = cs.diplomacy(state, *research[me]["span"]) if me in research else ({}, {})
    m["diplomacy"] = {str(o): s.replace("_", " ").title() for o, s in relations.items() if o != me}
    for pid, c in civs.items():
        c["myEnvoys"] = envoys.get(pid, 0)
    m["mapInfo"] = _map(width, height, grid, me, civs, cities) if grid else None
    return m


def _details(m, state, turn, width, height, cities, units, research, civs):
    """Adds what lib/civ6_detail.py reads: city work, religions, loyalty, experience, great person points, governors."""
    costs, at_plot = cd.districts(state, width, height), {(c["x"], c["y"]): c["name"] for c in cities}
    place = lambda p: at_plot.get(p) or f"{p[0]}, {p[1]}"
    faiths = cd.religions(state, turn)
    faith_name = lambda r: (faiths[r]["name"] if r in faiths else "") or cs.name(r)
    for c, out in zip(cities, m["cities"]):
        d = cd.city(state, c["at"], c["end"], c["population"])
        now = d["queue"][0] if d["queue"] else None
        out["queue"] = [cs.name(q["type"]) for q in d["queue"]]
        out["producedSoFar"] = round(d["banked"].get(now["type"], 0)) if now else None
        out["productionCost"] = costs.get(now["plot"]) if now and now["type"].startswith("DISTRICT_") else None
        out["banked"] = {cs.name(t): round(v) for t, v in d["banked"].items() if round(v) and not (now and t == now["type"])}
        out["food"] = None if d["food"] is None else round(d["food"], 1)
        out["border"] = None if d["border"] is None else round(d["border"], 1)
        out["loyalty"] = [round(v, 1) for v in d["loyalty"]] if d["loyalty"] else None
        out["religion"] = faith_name(d["majority"]) if d["majority"] else None
        out["followers"] = {faith_name(r) if r else "None": f for r, f, _ in d["religions"]}
    promotions = cd.flag_tables(state, "PROMOTION")
    m["myUnits"] = []
    for i, u in enumerate(units):
        if u["owner"] != m["me"]:
            continue
        end = units[i + 1]["at"] if i + 1 < len(units) else len(state)
        xp, level, taken = cd.experience(state, u["at"], end, promotions) or (None, None, [])
        route, spread = cd.errand(state, u["at"], end)
        job = ""
        if route:
            job = f"trade route from {place(route[2])} to {place(route[1])} since turn {route[0]}"
        elif spread:
            job = f"{spread[1]} spreads of {faith_name(spread[0])} left"
        elif u["type"] == "UNIT_BUILDER":
            job = f"{cs.i32(state, u['at'] + 80) // 256} builds left"
        m["myUnits"].append({"unit": cs.name(u["type"]), "x": u["x"], "y": u["y"], "damage": u["damage"], "formation": u["formation"],
                             "xp": xp, "level": level, "promotions": names(taken), "job": job})
    purse = cd.treasury(state, [(p, r["span"][0]) for p, r in research.items()])
    for pid, c in civs.items():
        p = purse.get(pid, {})
        c["faith"], c["pantheon"] = p.get("faith"), cs.name(p["pantheon"]) if p.get("pantheon") else None
        c["favour"] = p.get("favour")
        c["greatPoints"] = {cs.name(k): [round(v, 1) for v in pair] for k, pair in
                            cd.great_person_points(state, *research[pid]["span"]).items()} if c["major"] and pid in research else {}
    m["greatOffers"] = {cs.name(k): [cs.name(who), cost] for k, (who, cost) in cd.great_person_offers(state).items()}
    m["religions"] = [{"name": faith_name(r), "founder": f["founder"], "turn": f["turn"], "holy": place(f["holy"]), "beliefs": names(f["beliefs"])}
                      for r, f in sorted(faiths.items(), key=lambda kv: kv[1]["turn"])]
    by_id = {(c["owner"], c["id"]): c["name"] for c in cities}
    m["governors"] = [{"owner": owner, "governor": cs.name(g), "city": by_id.get(where) if where else None, "inPost": ready, "promotions": names(p)}
                      for owner, g, where, ready, p in cd.governors(state)]


def _map(width, height, grid, me, civs, cities):
    terrains, land = Counter(), 0
    resources, improvements, natural = Counter(), Counter(), set()
    for terrain, feature, resource, improvement, owner in grid:
        t = (terrain or "").removeprefix("TERRAIN_")
        terrains[t.replace("_", " ").lower()] += 1
        land += t not in ("OCEAN", "COAST")
        if feature in cs.DB["natural_wonders"]:
            natural.add(cs.name(feature))
        if owner == me:
            if resource:
                resources[cs.name(resource)] += 1
            if improvement:
                improvements[cs.name(improvement)] += 1
    letters = {}
    for pid, c in civs.items():
        if c["major"]:
            letters[pid] = next(ch for ch in c["civ"].upper() + "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if ch.isalpha() and ch not in letters.values())
    centres = {(c["x"], c["y"]) for c in cities}
    picture = []
    for y in range(height - 1, -1, -1):
        line = []
        for x in range(width):
            terrain, owner = grid[y * width + x][0], grid[y * width + x][4]
            t = (terrain or "").removeprefix("TERRAIN_")
            if (x, y) in centres:
                ch = "@"
            elif owner is not None:
                ch = letters.get(owner, "+")
            elif t in ("OCEAN", "COAST"):
                ch = "~" if t == "OCEAN" else "-"
            elif t.endswith("MOUNTAIN"):
                ch = "^"
            else:
                ch = LAND.get(t.removesuffix("_HILLS"), "?")
            line.append(ch)
        picture.append((" " if y % 2 else "") + " ".join(line))
    return {"width": width, "height": height, "land": land, "terrain": dict(terrains.most_common()), "resources": dict(resources.most_common()),
            "improvements": dict(improvements.most_common()), "natural": sorted(natural), "picture": picture,
            "legend": {letter: civs[p]["civ"] for p, letter in letters.items()},
            # Mountains never move, unlike coasts (floods) or features, so they name the map across a whole game.
            "id": f"{zlib.crc32(bytes(str(t[0]).endswith('_MOUNTAIN') for t in grid)) & 0xFFFF:04x}"}
