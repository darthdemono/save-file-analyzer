"""Civilization VI saves (.Civ6Save): game settings, every player slot, mods and DLC from the header;
city names from the compressed game state. Tile map, units and per-city figures are hashed binary and not decoded."""
import json, os, re, time
from collections import Counter

from lib import civ6_entries
from lib.common import SaveError, blob, bullets, mtime, table

NAME = "Civilization VI"
SUFFIXES = (".civ6save",)
_TAIL = "Sid*Civilization VI*/Saves"
ROOTS = (f"~/Documents/My Games/{_TAIL}", f"/mnt/*/Documents/My Games/{_TAIL}", f"/mnt/*/Backup/Documents/My Games/{_TAIL}",
         f"~/Games/Heroic/Prefixes/*/drive_c/users/*/Documents/My Games/{_TAIL}", "~/.local/share/aspyr-media/" + _TAIL)
FIELDS = {"leader": "5f5ecde8", "civ": "2f5c5e9d", "level": "beab55ca", "kind": "95b942ce", "alive": "a6dfa762",
          "turn": "cb21b07a", "agenda": "0faa43c6", "player": "fd6bb9da"}


def pretty(token):
    text = re.sub(r"^(LOC_)?(LEADER_MINOR_CIV|LEADER|CIVILIZATION_LEVEL|CIVILIZATION|DIFFICULTY|GAMESPEED|MAPSIZE|RULESET|ERA|AGENDA|CITY_NAME)_", "", str(token or ""))
    return re.sub(r"_STK$|_NAME$", "", text).replace("_", " ").title()


def _title(value):
    try:
        key, texts = next(iter(json.loads(value).items()))
    except (ValueError, TypeError, StopIteration, AttributeError):
        return str(value)
    return next((t["text"] for t in texts if t.get("locale") == "en_US"), key.removeprefix("LOC_").removesuffix("_MOD_TITLE").replace("_", " ").title())


def read(path):
    data = blob(path)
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
    cities = Counter()
    if state_at is not None:
        state = civ6_entries.game_state(data, state_at)
        cities.update(t.decode() for t in re.findall(rb"LOC_CITY_NAME_[A-Z0-9_]+", state))
    civs = []
    for pid, p in sorted(players.items()):
        if p.get("civ"):
            civs.append({"id": pid, "civ": pretty(p["civ"]), "leader": pretty(p.get("leader")), "level": pretty(p.get("level")),
                         "human": p.get("kind") == 3, "alive": p.get("alive"), "agenda": pretty(p.get("agenda"))})
    return {
        "file": os.path.basename(path), "year": time.strftime("%Y", time.localtime(mtime(path))),
        "saveName": first.get("b0134c1e"), "gameName": first.get("3edccacf"), "turn": first["9d2ce6bd"],
        "leader": pretty(first.get("a1b2b76b")), "civ": pretty(first.get("bbe49aaf")), "difficulty": pretty(first.get("a816b47f")),
        "speed": pretty(first.get("99b0d905")), "mapSize": pretty(first.get("405c830b")),
        "map": str(first.get("5a87d863") or "").removesuffix(".lua"), "ruleset": pretty(first.get("de2559c4")),
        "startEra": pretty(first.get("550e17e7")), "gameVersion": first.get("da45053a"), "platform": first.get("f9376f30"),
        "civs": civs, "mods": sorted(mods.values()), "cities": {pretty(k): v for k, v in sorted(cities.items())},
        "bytes": len(data), "stateDecoded": state_at is not None,
    }


def md(m):
    L = [f"# Civilization VI save: {m['leader']}, turn {m['turn']}", "", f"_Source: `{m['file']}`_", ""]
    L += bullets([("Save name", m["saveName"]), ("Civilization", m["civ"]), ("Leader", m["leader"]), ("Turn", m["turn"]),
                  ("Difficulty", m["difficulty"]), ("Game speed", m["speed"]), ("Map", f"{m['map']}, {m['mapSize']}"),
                  ("Ruleset", m["ruleset"]), ("Start era setting", m["startEra"]), ("Game version", m["gameVersion"]),
                  ("Platform", m["platform"]), ("Save size", f"{m['bytes']:,} bytes")])
    major = [c for c in m["civs"] if c["level"] == "Full Civ"]
    L += [f"## Major civilizations ({len(major)})", ""]
    L += table(["Player", "Civilization", "Leader", "Who", "Alive", "Agenda"],
               [(str(c["id"]), c["civ"], c["leader"], "You" if c["human"] else "AI", c["alive"], c["agenda"]) for c in major])
    other = [c for c in m["civs"] if c["level"] != "Full Civ"]
    L += [f"## City-states and others ({len(other)})", ""] + table(["Player", "Name", "Type"], [(str(c["id"]), c["civ"], c["level"]) for c in other])
    L += [f"## City names referenced in the game state ({len(m['cities'])})", "",
          "Names that appear in the game state (founded cities and records about them); ownership is not decoded.", ""]
    L += table(["City name", "References"], sorted(m["cities"].items(), key=lambda kv: -kv[1]))
    L += [f"## Mods and DLC enabled ({len(m['mods'])})", ""] + [f"- {x}" for x in m["mods"]] + [""]
    L += ["## Not decoded", "", "Yields, science and culture progress, techs and civics researched, city populations, units and the "
          "tile map are stored as hashed binary inside the game state and are not decoded.", ""]
    return L


def row(m):
    majors = [c for c in m["civs"] if c["level"] == "Full Civ"]
    return f"{m['leader']} on {m['map']} ({m['year']})", {
        "Turn": m["turn"], "Difficulty": m["difficulty"], "Major civs alive": sum(1 for c in majors if c["alive"] is not False),
        "City-states": sum(1 for c in m["civs"] if c["level"] == "City State"), "City names": len(m["cities"])}


def seen(m):
    return {"City name": list(m["cities"])}
