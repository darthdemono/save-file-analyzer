#!/usr/bin/env python3
"""Build db/falloutshelter.json from a checkout of dneverson/fallout-shelter-save-editor.

  python3 tools/falloutshelter_names.py <checkout>/public/gamedata

The editor is MIT licensed but the names are the game's own, so the file stays local and uncommitted."""
import json, sys
from pathlib import Path


def build(folder):
    def load(name):
        return json.loads(Path(folder, name + ".json").read_text(encoding="utf-8-sig"))

    quests, text = load("quests"), load("objectives")["resolvedText"]
    words = quests["resolvedText"]
    pets = load("pets")
    return {
        "gameVersion": load("meta")["gameVersion"],
        "weapons": {x["id"]: [x["name"], str(x["codeId"]), x["rarity"], f"{x['damageMin']} to {x['damageMax']}"] for x in load("weapons")},
        "outfits": {x["id"]: [x["name"], str(x["codeId"]), x["rarity"], " ".join(f"{k}+{v}" for k, v in x["special"].items() if v)] for x in load("outfits")},
        "junk": {x["id"]: [x["name"], str(x["codeId"]), x["rarity"]] for x in load("junk")},
        "pets": {x["id"]: [x["name"], str(x["codeId"]), x["rarity"], x["breed"]] for x in pets},
        "breeds": {str(x["breedCode"]): x["breed"] for x in pets},
        "unique": {k: f"{v['name']} {v['lastName']}".strip() for k, v in load("unique-dwellers").items()},
        "rooms": {k: v["name"] for k, v in load("room-metadata")["rooms"].items()},
        "unlocks": load("unlockables")["roomUnlocks"],
        "recipes": load("unlockables")["recipes"],
        "ascendancy": {k: v["ascendancyId"] for k, v in load("unique-dwellers").items() if v.get("ascendancyId", -1) != -1},
        "training": {k: v["primaryStat"] for k, v in load("room-metadata")["rooms"].items() if v.get("class") == "Training"},
        "quests": {q["m_questName"]: words.get(q["m_questTitleLocID"], q["m_questName"]) for q in quests["quests"]},
        "questlines": [[line["title"], [n for node in line["nodes"] for n in node["questNames"]]] for line in quests["questlines"]],
        "objectives": {o["m_objectiveID"]: text.get(o["m_descriptionLocalizerKey"], o["m_objectiveID"]) for o in load("objectives")["objectives"]},
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out = Path(__file__).resolve().parents[1] / "db" / "falloutshelter.json"
    data = build(sys.argv[1])
    out.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"{out}: " + ", ".join(f"{len(v)} {k}" for k, v in data.items() if k != "gameVersion"))
