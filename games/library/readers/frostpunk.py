"""Frostpunk saves (Liquid Engine archives). The save stores ids; names and texts come from
db/frostpunk_names.json, built from your own install by tools/frostpunk_names.py. Without it, ids are shown."""
import os

from lib import frostpunk_entities, frostpunk_save, liquid
from lib.common import SaveError, blob, bullets, table
from lib.frostpunk_names import name, num, pairs

NAME = "Frostpunk"
SUFFIXES = (".save", ".alt", "ProfileData.bin")
ROOTS = ("~/Games/Heroic/Prefixes/Frostpunk/drive_c/users/*/AppData/Roaming/Goldberg SteamEmu Saves/323190/remote",
         "/mnt/*/Backup/AppData/Roaming/Goldberg SteamEmu Saves/323190/remote",
         "~/.local/share/Steam/userdata/*/323190/remote", "/mnt/*/SteamLibrary/userdata/*/323190/remote")


def read(path):
    streams = liquid.streams(blob(path))
    if os.path.basename(path) == "ProfileData.bin":
        if not streams:
            raise SaveError("no data stream in the profile")
        return {"profile": True, "file": os.path.basename(path), "data": liquid.Archive(streams[0]).root()}
    if len(streams) < 2:
        raise SaveError("not a Frostpunk save")
    meta = liquid.Archive(streams[0]).root()
    _, systems, _ = liquid.scene(streams[1])
    return {"file": os.path.basename(path), **frostpunk_save.extract(meta, systems), **frostpunk_entities.extract(streams[1])}


def profile_md(m):
    L = [f"# Frostpunk profile: {m['file']}", ""]
    for key, value in m["data"].items():
        if isinstance(value, list):
            rows = [(name(k), name(v) if isinstance(v, str) else num(v)) for k, v in pairs(value)]
            L += [f"## {key} ({len(value)})", ""] + table(["Name", "Value"], rows)
    return L


def people_md(m):
    L = ["## People", ""] + bullets([
        ("Citizens", m["citizens"]), ("Average discontent (0 to 1)", m["discontent"]), ("Average hope (0 to 1)", m["hope"]),
        ("Deaths", m["deaths"]), ("Deaths while away", m["absent"]), ("Losses of all kinds", m["losses"]),
        ("Survivors rescued", m["rescued"])])
    L += table(["Loss cause", "People"], m["causes"]) + table(["Survivors came from", "People"], m["rescuedFrom"])
    L += ["## Recorded statistics", ""] + table(["Statistic", "Value"], m["gameplay"])
    L += ["## Recent discontent changes", ""] + table(["When", "Reason", "Change", "Citizens"], m["changes"])
    return L + ["## Unmet needs", ""] + table(["Need", "Citizens without it"], m["needs"])


def economy_md(m):
    heads = ["Resource", "Stored", "Capacity", "Gathered in total", "Recent income", "Recent spending", "Shown in game"]
    L = ["## Resources", ""] + table(heads, m["resources"])
    L += ["## Buildings", ""] + bullets([("Constructed", m["buildings"][1]), ("Active", m["buildings"][0])])
    names = [r[0] for r in m["resources"]]
    for label, title in (("earned", "Earned per day"), ("spent", "Spent per day")):
        rows = [[d] + [values.get(r, 0) for r in names] for d, values in m["daily"].get(label, [])]
        L += [f"## {title}", ""] + table(["Day"] + names, rows)
    L += ["## Running estimates", "", "The game's own estimate; an empty last column means the stock is not running out.", ""]
    L += table(["Resource", "Daily income", "Daily upkeep", "Days until empty"], m["estimates"])
    L += ["## Stockpile history", "", f"The game keeps {max(map(len, m['history'].values()), default=0)} samples per resource in a ring; "
          f"the write position is {m['historyAt']}. Samples are listed oldest first.", ""]
    at = m["historyAt"] or 0
    for res, rows in m["history"].items():
        ordered = [r for r in rows[at:] + rows[:at] if any(r)]
        if ordered:
            L += [f"### {res}", ""] + table(["#", "Lowest", "Highest", "Income", "Spending", "Upkeep"],
                                            [(i + 1, *r) for i, r in enumerate(ordered)])
    return L


def city_md(m):
    share = f"{m['progress']:.0%}" if m["progress"] is not None else ""
    L = ["## Research", ""] + bullets([("Researched", len(m["researched"])), ("In progress", m["researching"]), ("Progress", share)])
    L += table(["Technology", "Internal name", "State"], m["technologies"])
    L += [f"## Book of Laws and social buildings in force ({len(m['laws'])})", ""]
    L += table(["Passed on day", "Law or building", "Internal name"], m["laws"]) + table(["State", "Entries"], m["lawStates"])
    L += ["## Policies", ""] + table(["Policy", "Choice"], m["policies"])
    L += ["## Abilities", ""] + table(["Ability", "Times used"], m["abilities"])
    L += [f"## Diary ({len(m['diary'])})", ""] + table(["When", "Entry", "Detail"], m["diary"])
    L += [f"## Decisions faced ({len(m['decisions'])})", ""] + table(["Last on day", "Event", "Times", "Chosen"], m["decisions"])
    L += [f"## Quests ({len(m['quests'])})", ""] + table(["#", "Quest", "Result", "Started", "Finished", "Objectives"], m["quests"])
    L += [f"## Scripted events fired ({len(m['events'])})", ""] + table(["Last on day", "Event", "Times"], m["events"])
    L += ["## Weather timeline", ""] + table(["From", "Weather"], m["weather"])
    return L + ["## Expedition sites", ""] + table(["State", "Sites"], m["expeditions"]) + table(["State", "Site"], m["sites"])


def entities_md(m):
    L = [f"## Buildings in the city ({len(m['buildings'])})", "",
         "x and z are map units. Residents and workers are the citizens assigned to the building.", ""]
    L += table(["Building", "State", "Switched off", "x", "z", "Residents", "Workers", "Extracts"], m["buildings"])
    heads = ["Name", "Sex", "Class", "Home", "Workplace", "Last meal", "Discontent", "Spouse", "Children", "Labels", "x", "z"]
    L += [f"## People and automatons ({len(m['people'])})", ""] + table(["Kind", "Count"], m["counts"])
    L += ["", "Children counts relatives recorded as the person's children; "
          "labels are the game's internal names. Absent citizens belong to the city but are not in it.", ""] + table(heads, m["people"])
    L += [f"## People lost ({len(m['lost'])})", ""] + table(["Day", "Name", "Sex", "Class", "Cause"], m["lost"])
    return L


def md(m):
    if m.get("profile"):
        return profile_md(m)
    L = [f"# Frostpunk: {m['city']}, day {m['day']}", "", f"_Source: `{m['file']}`_", "", "## At a glance", ""]
    L += bullets([("Citizens", m["citizens"]), ("Deaths", m["deaths"]), ("Average hope (0 to 1)", m["hope"]),
                  ("Average discontent (0 to 1)", m["discontent"]), ("Research done", len(m["researched"])), ("Laws in force", len(m["laws"]))])
    L += ["## City", ""]
    L += bullets([("Scenario", m["scenario"]), ("City time", m["now"]), ("Saved", m["written"]), ("Save name", m["save"]),
                  ("Game version", m["version"]), ("Temperature", f"{m['temperature']} °C"), ("Weather", m["weatherNow"]),
                  ("Ironman", "yes" if m["ironman"] else "no")])
    L += ["## Difficulty", ""] + table(["Setting", "Level"], m["difficulty"])
    L += ["## Heat and society meters", ""] + bullets(m["heat"]) + table(["Meter", "Value", "Enabled"], m["meters"])
    L += people_md(m) + economy_md(m) + city_md(m) + entities_md(m)
    return L + ["## Not decoded", "", f"All {m['systems']} game systems and {m['entities']} scene entities are read. Props, "
                "resource piles, the street grid, the snow layer and the city timelapse are not turned into tables.", ""]


def latest(files):
    return [f for f in files if not f.endswith(".alt")]


def row(m):
    if m.get("profile"):
        return "Profile", {}
    stock = {r[0]: r[1] for r in m["resources"]}
    return f"{m['city']} {m['game']}", {
        "Day": m["day"], "Scenario": m["scenario"], "Citizens": m["citizens"], "Deaths": m["deaths"],
        "Coal": stock.get("Coal"), "Wood": stock.get("Wood"), "Researched": len(m["researched"]), "Laws": len(m["laws"])}


def seen(m):
    if m.get("profile"):
        return {}
    return {"Technology": m["researched"], "Law or building": [b for _, b, _ in m["laws"]], "Scenario": [m["scenario"]]}
