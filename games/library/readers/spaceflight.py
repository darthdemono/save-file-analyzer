"""Spaceflight Simulator worlds: the JSON text files of one folder under Saving/Worlds."""
import datetime, json, math, os
from collections import Counter
from pathlib import Path

from lib.common import SaveError, blob, bullets, duration, find as files, mtime, table, when

NAME = "Spaceflight Simulator"
SUFFIXES = ("WorldState.txt",)
ROOTS = ("~/Games/SteamLibrary/steamapps/common/Spaceflight Simulator/Spaceflight Simulator Game/Saving/Worlds",
         "~/.local/share/Steam/steamapps/common/Spaceflight Simulator/Spaceflight Simulator Game/Saving/Worlds",
         "~/Games/Heroic/*/Spaceflight Simulator*/Spaceflight Simulator Game/Saving/Worlds",
         "/mnt/*/Backup/Spaceflight Simulator/Saving/Worlds", "/mnt/*/Backup/Documents/Spaceflight Simulator/Saving/Worlds")
HEIGHT_LOG = 7  # the one progress log kind that the flight log confirms: its values are the height milestones


def find(roots):
    return [p for p in files(roots, SUFFIXES) if os.path.basename(p) == "WorldState.txt" and "RevertLaunch" not in Path(p).parts]


def load(folder, name, default=None):
    path = Path(folder, name)
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError:
        raise SaveError(f"{name} is not readable JSON")


def world_of(path):
    """(world folder, which copy) for .../<world>/Persistent|Quicksaves/x|Backup/y/WorldState.txt."""
    folder = Path(path).parent
    if folder.parent.name in ("Quicksaves", "Backup"):
        return folder.parent.parent, f"{folder.parent.name}/{folder.name}"
    if folder.name == "Persistent":
        return folder.parent, "Persistent"
    return folder, folder.name


def read(path):
    try:
        state = json.loads(blob(path).decode("utf-8-sig"))
        folder = Path(path).parent
        if "worldTime" not in state:
            raise SaveError("not a Spaceflight Simulator world state")
    except (ValueError, TypeError):
        raise SaveError("not a Spaceflight Simulator world state")
    world, copy = world_of(path)
    m = {"path": str(path), "world": world.name, "copy": copy, "state": state,
         "version": load(folder, "Version.txt"), "settings": load(world, "WorldSettings.txt", {}),
         "rockets": load(folder, "Rockets.txt", []), "branches": load(folder, "Branches.txt", {}),
         "challenges": load(folder, "Challenges.txt", []), "logs": load(folder, "Achievements.txt", []),
         "astronauts": load(folder, "Astronauts.txt"), "blueprints": []}
    for bp in sorted([*world.glob("BlueprintPersistent/Blueprint.txt"), *world.parent.parent.glob("Blueprints/*/Blueprint.txt")]):
        data = load(bp.parent, bp.name, {})
        parts = data.get("parts", [])
        if parts:
            label = "Editor (not saved as a blueprint)" if bp.parent.name == "BlueprintPersistent" else bp.parent.name
            m["blueprints"].append((label, len(parts), len(data.get("stages", [])), Counter(p.get("n") for p in parts)))
    return m


def none(value):
    return "none" if value in (None, "null") else value


def rocket_row(number, r):
    loc = r.get("location", {})
    pos, vel = loc.get("position", {}), loc.get("velocity", {})
    fuel = [p["N"]["fuel_percent"] for p in r.get("parts", []) if "fuel_percent" in p.get("N", {})]
    return (r.get("rocketName") or f"Unnamed craft {number}", loc.get("address"), round(math.hypot(pos.get("x", 0), pos.get("y", 0))),
            round(math.hypot(vel.get("x", 0), vel.get("y", 0)), 1), len(r.get("parts", [])), len(r.get("stages", [])),
            f"{sum(fuel) / len(fuel):.0%}" if fuel else "no tanks", f"{r.get('throttlePercent', 0):.0%} {'on' if r.get('throttleOn') else 'off'}")


def events(m):
    return sorted(((float(e[1]), branch, e[0], e[2:]) for branch, b in m["branches"].items() for e in b.get("E", [])
                   if len(e) > 1), key=lambda x: x[0])


def bodies(m):
    out = {r.get("location", {}).get("address") for r in m["rockets"]}
    out |= {rest[0] for _, _, kind, rest in events(m) if kind == "Planet" and rest}
    return sorted(b for b in out if b)


def heights(m):
    return [a["value"] for a in m["logs"] if a.get("type") == HEIGHT_LOG]


def md(m):
    settings, state = m["settings"], m["state"]
    cheats = [k for k, v in settings.get("cheats", {}).items() if v]
    play = settings.get("playtime", {})
    ticks = play.get("lastPlayedTime_Ticks")
    last = (datetime.datetime(1, 1, 1) + datetime.timedelta(microseconds=ticks // 10)).strftime("%d-%m-%Y %H:%M") if ticks else None
    parts = Counter(p.get("n") for r in m["rockets"] for p in r.get("parts", []))
    total = play.get("totalPlayTime_Seconds")
    L = [f"# {NAME}: {m['world']}", "", f"_Source: `{m['world']}/{m['copy']}`_", "", "## At a glance", ""]
    L += bullets([("World", m["world"]), ("Copy read", m["copy"]), ("Saved (file time)", when(mtime(m["path"]))),
                  ("Game version", m["version"]), ("Solar system", settings.get("solarSystem", {}).get("name") or "the built in one"),
                  ("Time played", duration(total) if total is not None else None), ("Last played", last),
                  ("Craft in flight", len(m["rockets"])), ("Parts in flight", sum(parts.values())),
                  ("Flight log branches", len(m["branches"])), ("Challenges completed", len(m["challenges"])),
                  ("Highest height milestone (m)", max(heights(m), default=None)), ("Bodies on record", ", ".join(bodies(m))),
                  ("Game mode number", settings.get("mode", {}).get("mode")),
                  ("Difficulty number", settings.get("difficulty", {}).get("difficulty")),
                  ("Cheats on", ", ".join(cheats) or "none")])

    L += ["## Craft", ""]
    L += table(["Craft", "Body", "Distance from body centre (m)", "Speed (m/s)", "Parts", "Stages", "Average fuel", "Throttle"],
               [rocket_row(i + 1, r) for i, r in enumerate(m["rockets"])])
    L += ["## Parts in flight", ""] + table(["Part", "Number"], parts.most_common())
    crew = [(p["T"]["astronaut"], p["n"]) for r in m["rockets"] for p in r.get("parts", []) if p.get("T", {}).get("astronaut")]
    if crew:
        L += ["## Crew aboard", ""] + table(["Astronaut", "Part"], crew)
    if m["astronauts"]:
        L += ["## Astronauts", "", "```json", json.dumps(m["astronauts"], indent=1, ensure_ascii=False)[:4000], "```", ""]

    L += ["## Challenges completed", "", "The game's full challenge list is not in the save, so there is no list of what is left.", ""]
    L += table(["Challenge"], [(c.replace("_", " "),) for c in m["challenges"]])
    L += ["## Progress log", "", f"Kind {HEIGHT_LOG} entries are height milestones. The other kind numbers are not decoded.", ""]
    L += table(["Entry", "Value", "Body"], [("Height milestone" if a.get("type") == HEIGHT_LOG else f"Kind {a.get('type')}",
                                             a.get("value"), a.get("planet", "")) for a in m["logs"]])

    log = events(m)
    L += ["## Flight events", ""] + bullets([("Events", len(log))] + Counter(e[2] for e in log).most_common())
    changes = [e for e in log if e[2] != "Planet"]
    L += [f"The latest {min(len(changes), 100)} of {len(changes)} events other than body changes. Times are the world clock in seconds.", ""]
    L += table(["World clock", "Branch", "Event", "Detail"], [(round(t), b, kind, " ".join(rest)) for t, b, kind, rest in changes[-100:]])

    if m["blueprints"]:
        L += ["## Blueprints", ""] + table(["Blueprint", "Parts", "Stages"], [b[:3] for b in m["blueprints"]])
        for name, _, _, count in m["blueprints"]:
            L += [f"### {name}", ""] + table(["Part", "Number"], count.most_common())
    L += ["## World state", ""]
    L += bullets([("World clock (s)", round(state["worldTime"])), ("Time warp step", state.get("timewarpPhase")),
                  ("Map open", state.get("mapView")), ("Map centred on", state.get("mapAddress")),
                  ("Controlled craft", none(state.get("playerAddress"))), ("Target", none(state.get("targetAddress")))])
    L += ["Not decoded: game mode and difficulty numbers, progress log kinds other than height, part shapes and burn marks.", ""]
    return L


def row(m):
    return m["world"], {"Craft": len(m["rockets"]), "Parts in flight": sum(len(r.get("parts", [])) for r in m["rockets"]),
                        "Flight branches": len(m["branches"]), "Challenges": len(m["challenges"]),
                        "Progress log entries": len(m["logs"]), "World clock (s)": round(m["state"]["worldTime"])}


def seen(m):
    return {"Challenges": [c.replace("_", " ") for c in m["challenges"]], "Bodies": bodies(m),
            "Parts": sorted({p.get("n") for r in m["rockets"] for p in r.get("parts", [])} - {None})}
