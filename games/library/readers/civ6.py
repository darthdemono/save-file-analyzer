"""Civilization VI saves (.Civ6Save): settings and player slots from the header; map, cities, units,
research, government, wonders, wars, great people and the game's own per-turn history from the compressed state."""
from lib import civ6_md
from lib.civ6_model import read  # noqa: F401  (the reader interface)

NAME = "Civilization VI"
SUFFIXES = (".civ6save",)
_TAIL = "Sid*Civilization VI*/Saves"
ROOTS = (f"~/Documents/My Games/{_TAIL}", f"/mnt/*/Documents/My Games/{_TAIL}", f"/mnt/*/Backup/Documents/My Games/{_TAIL}",
         f"~/Games/Heroic/Prefixes/*/drive_c/users/*/Documents/My Games/{_TAIL}", "~/.local/share/aspyr-media/" + _TAIL)
md = civ6_md.document


def row(m):
    me = next(c for c in m["civs"] if c["id"] == m["me"])
    now = me["now"]
    mine = [c for c in m["cities"] if c["owner"] == m["me"]]
    return f"{m['leader']} on {m['map']}, {m['mapSize']} map {(m['mapInfo'] or {}).get('id', '?')}", {
        "Turn": m["turn"], "Score": now.get("Score"), "Science per turn": now.get("Science per turn"),
        "Culture per turn": now.get("Culture per turn"), "Cities": me["cities"], "Citizens": me["population"],
        "Technologies": len(me["techs"]), "Civics": len(me["civics"]), "Wonders": sum(len(c["wonders"]) for c in mine),
        "Gold": None if me["gold"] is None else round(me["gold"]), "Faith per turn": now.get("Faith per turn"),
        "Tiles": me["tiles"], "Units": sum(me["units"].values()), "Difficulty": m["difficulty"]}


def seen(m):
    me = next(c for c in m["civs"] if c["id"] == m["me"])
    name = civ6_md.who(m)
    mine = [c for c in m["cities"] if c["owner"] == m["me"]]
    majors = {c["id"] for c in m["civs"] if c["major"]}
    return {"Your city": [c["name"] for c in mine], "Your wonder": [w for c in mine for w in c["wonders"]],
            "Technology": me["techs"], "Civic": me["civics"], "Government": me["governments"],
            "Great person you recruited": [x["subjects"]["GREAT_PERSON_INDIVIDUAL"] for x in m["moments"] if x["player"] == m["me"]
                                           and x["type"].startswith("MOMENT_GREAT_PERSON_CREATED") and "GREAT_PERSON_INDIVIDUAL" in x["subjects"]],
            "War": [f"{name(a)} on {name(d)}, turn {t}" for t, a, d in m["wars"] if a in majors and d in majors]}
