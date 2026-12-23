"""GTA Vice City PC saves (GTAVCsfN.b)."""
import glob, os, re

from lib.common import base, blob, bullets, find as _find, table
from lib.gtavc import MODS, decode

NAME = "Grand Theft Auto: Vice City"
ROOTS = ("~/Games/*/Saves", "~/Games/BANGLA GTA VICE CITY", "~/Documents/GTA Vice City User Files",
         "/mnt/*/Backup/Documents/GTA Vice City User Files",
         "~/Games/Heroic/Prefixes/default/*/pfx/drive_c/users/steamuser/Documents/GTA Vice City User Files")
def find(roots):
    return [p for p in _find(roots, (".b",)) if os.path.basename(p).lower().startswith("gtavcsf")]


def mods(path):
    """Vehicle loader archives are named x<model id>_<name>.7z."""
    game = os.path.dirname(os.path.dirname(str(path)))
    found = (re.match(r"x(\d+)_(.+)\.(7z|zip)$", os.path.basename(f)) for f in glob.glob(f"{glob.escape(game)}/mvl/vehicles/x*"))
    return {int(m[1]): m[2] for m in found if m}


def read(path):
    MODS.clear()
    MODS.update(mods(path))
    return {"path": str(path), **decode(blob(path))}


# what each side job needs for 100 %, from the game's published completion list: (label, statistic, target)
GOALS = (("Vigilante level", "Highest vigilante level", 12), ("Paramedic level", "Highest paramedic level", 12),
         ("Firefighter level", "Fire truck level", 12), ("Taxi passengers", "Taxi passengers dropped off", 100),
         ("Pizzas delivered (ten levels)", "Pizzas delivered", 55), ("Ice creams sold", "Ice creams sold", 50),
         ("Stores knocked off", "Stores knocked off", 15), ("Phone assassinations", "Assassination contracts completed", 5))


def checklist(m):
    """(goal, done, needed, state) for everything countable that the save records."""
    f, i = m["stats"]["figures"], m["info"]
    rows = [("Completion points", round(m["stats"]["progress"]), round(m["stats"]["progress_total"])),
            ("Hidden packages", i["packages"], i["packages_total"]), ("Unique jumps", f["Unique jumps completed"], f["Unique jumps total"]),
            ("Rampages", f["Rampages passed"], f["Rampages total"])]
    rows += [(label, f[key], need) for label, key, need in GOALS]
    return [(label, done, need, "done" if done >= need else f"{need - done} to go") for label, done, need in rows]


def md(m):
    w, p, g, i, s = m["world"], m["player"], m["garages"], m["info"], m["stats"]
    f = s["figures"]
    pos = ", ".join(f"{v:.0f}" for v in p["position"])
    accuracy = f"{100 * f['Bullets that hit'] / f['Bullets fired']:.1f} %" if f["Bullets fired"] else None
    goals = checklist(m)
    L = [f"# {NAME}: {base(m['path'])}", "", "## At a glance", ""]
    L += bullets([("Folder", os.path.dirname(m["path"])), ("Saved (inside the file)", w["saved"]),
                  ("Last mission passed", w["mission"]), ("Completion", f"{s['percent']} % ({s['progress']:.0f} of {s['progress_total']:.0f})"),
                  ("Money", i["money"]), ("Hidden packages", f"{i['packages']} of {i['packages_total']}"),
                  ("Days passed", f["Days passed"]), ("In-game clock", w["clock"]),
                  ("Play time on the game timer", f"{w['timer_ms'] // 3600000}h {w['timer_ms'] // 60000 % 60:02d}m"),
                  ("Build", "Steam" if w["steam"] else "retail"),
                  ("Countable goals finished", f"{sum(g[3] == 'done' for g in goals)} of {len(goals)}")])
    L += ["## Completion checklist", "", "Targets for the side jobs come from the game's published 100 % list; the rest are stored in the save.", ""]
    L += table(["Goal", "Done", "Needed", "State"], goals)
    L += ["## Tommy", ""] + bullets([("Health", f"{p['health']:.0f} of {i['max_health']}"), ("Armour", f"{p['armour']:.0f} of {i['max_armour']}"),
                                     ("Model", p["model"]), ("Position", pos), ("Interior", w["interior"]),
                                     ("Highest wanted level allowed", p["max_wanted"]), ("Infinite sprint", i["infinite_run"]),
                                     ("Fast reload", i["fast_reload"]), ("Fireproof", i["fireproof"]),
                                     ("Keeps weapons when busted", i["jail_free"]), ("Keeps weapons when wasted", i["free_health"]),
                                     ("Drive-by", i["drive_by"])])
    L += ["## Weapons carried", ""] + table(["Slot", "Weapon", "Ammunition"], p["weapons"])
    L += ["## Statistics", ""] + table(["Figure", "Value"], [*f.items(), ("Shooting accuracy", accuracy)])
    L += ["## People wasted by kind", ""] + table(["Kind", "Count"], sorted(s["kills"], key=lambda r: -r[1]))
    L += ["## Radio listening", ""] + table(["Station", "Hours"], sorted(((a, round(v, 2)) for a, v in s["radio"]), key=lambda r: -r[1]))
    L += ["## Best race and vehicle mission times", "", "Listed by the game's own slot number; values are seconds.", ""]
    L += table(["Slot", "Value"], s["best"]) + ["## Minigame records", ""] + table(["Slot", "Value"], s["minigames"])
    L += ["## Cars stored in garages", ""] + bullets([("Garages", g["count"]), ("Free bombs", g["free_bombs"]), ("Free resprays", g["free_resprays"])])
    L += table(["Garage slot", "Vehicle", "Colour 1", "Colour 2", "Proofs", "Bomb", "Parked at"], g["cars"])
    L += ["## Vehicles standing in the world", ""] + table(["Vehicle", "Kind", "At"], m["vehicles"])
    L += ["## Parked vehicle spawns switched on", ""] + bullets([("Generators", m["generators"]["total"]), ("Switched on", len(m["generators"]["rows"]))])
    L += table(["Vehicle", "At"], m["generators"]["rows"])
    L += ["## Gangs", ""] + table(["Gang", "Car", "Weapons"], m["gangs"])
    L += ["## World and script state", ""] + bullets([("Placed objects saved", m["objects"]), ("Script variables", w["globals"]),
                                                     ("Script variables not zero", w["globals_set"]),
                                                     ("Running scripts", ", ".join(w["scripts"])), ("Last mission key", s["last_key"])])
    L += table(["Pickup type number", "Pickups"], sorted(m["pickups"].items()))
    L += ["## Not decoded", "", "Named mission flags and property names live in the script variables, which the save stores without names.", ""]
    return L


def row(m):
    w, s, i, f = m["world"], m["stats"], m["info"], m["stats"]["figures"]
    folder = os.path.dirname(m["path"])
    run = os.path.basename(folder)
    if run == "Saves":  # an installed game rather than a folder of a save pack
        run = os.path.basename(os.path.dirname(folder))
    return run, {"Saved": w["saved"], "Last mission": w["mission"], "Completion %": s["percent"], "Money": i["money"],
                 "Packages": i["packages"], "Days": f["Days passed"], "Wasted by you": f["People wasted by you"],
                 "Busted": f["Times busted"], "Hospital": f["Hospital visits"], "Jumps": f["Unique jumps completed"],
                 "Rampages": f["Rampages passed"], "Properties": f["Properties owned"]}


def seen(m):
    return {"Weapons": [w for _, w, _ in m["player"]["weapons"]], "Stored vehicles": [c[1] for c in m["garages"]["cars"]]}
